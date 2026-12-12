(function () {
  "use strict";

  var shell = document.getElementById("ide-shell");
  var dataNode = document.getElementById("workspace-files-data");
  var mayEdit = document.getElementById("workspace-form") !== null;
  var supportedLanguages = {
    html: { id: "html", label: "HTML", pane: "html" },
    htm: { id: "html", label: "HTML", pane: "html" },
    css: { id: "css", label: "CSS", pane: "css" },
    js: { id: "javascript", label: "JavaScript", pane: "javascript" },
    py: { id: "python", label: "Python", pane: "javascript" },
    php: { id: "php", label: "PHP", pane: "javascript" }
  };
  var files = [];
  var selected = { html: null, css: null, javascript: null };
  var editors = {};
  var activePane = "html";
  var dirty = false;
  var loadingModel = false;
  var previewTimer;
  var theme = "vs-dark";
  var filesLoadFailed = false;

  try {
    files = JSON.parse(dataNode.textContent || "[]");
  } catch (error) {
    files = [];
    filesLoadFailed = true;
    setStatus("Saved files could not be loaded.");
  }

  if (!files.length && !filesLoadFailed && mayEdit) {
    files = [
      {
        path: "index.html",
        language: "html",
        content: "<!doctype html>\n<html lang=\"en\">\n<head>\n  <meta charset=\"utf-8\">\n  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">\n  <title>My solution</title>\n</head>\n<body>\n  <main>\n    <h1>My solution</h1>\n  </main>\n</body>\n</html>\n"
      },
      {
        path: "style.css",
        language: "css",
        content: "body {\n  font-family: system-ui, sans-serif;\n  margin: 2rem;\n}\n"
      },
      { path: "script.js", language: "javascript", content: "" }
    ];
  }

  function setStatus(message) {
    var status = document.getElementById("save-state");
    if (status) {
      status.textContent = message;
    }
  }

  function languageForPath(path) {
    var suffix = path.split(".").pop().toLowerCase();
    return supportedLanguages[suffix] || null;
  }

  function findFile(path) {
    return files.find(function (file) { return file.path === path; }) || null;
  }

  function currentLanguageFile(pane) {
    var expected = pane === "javascript" ? "javascript" : pane;
    var current = findFile(selected[pane]);
    if (current && current.language === expected) {
      return current;
    }
    return files.find(function (file) { return file.language === expected; }) || null;
  }

  function populateFileSelects() {
    document.querySelectorAll("[data-pane-select]").forEach(function (select) {
      var pane = select.dataset.paneSelect;
      var current = selected[pane];
      var paneFiles = files.filter(function (file) {
        var config = languageForPath(file.path);
        return config ? config.pane === pane : pane === activePane;
      });
      select.replaceChildren();
      var placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = paneFiles.length ? "Choose file…" : "No files";
      select.appendChild(placeholder);
      paneFiles.forEach(function (file) {
        var option = document.createElement("option");
        option.value = file.path;
        option.textContent = file.path;
        select.appendChild(option);
      });
      if (current && findFile(current)) {
        select.value = current;
      }
    });
  }

  function renderFileList() {
    var list = document.getElementById("file-list");
    list.replaceChildren();
    files.forEach(function (file) {
      var button = document.createElement("button");
      button.type = "button";
      button.className = "ide-file-item";
      button.textContent = file.path;
      button.dataset.path = file.path;
      var language = languageForPath(file.path);
      button.title = language ? language.label : "Unsupported file type";
      button.addEventListener("click", function () {
        var target = language ? language.pane : activePane;
        openFile(target, file.path);
      });
      list.appendChild(button);
    });
    document.querySelectorAll("[data-pane-select]").forEach(function (select) {
      select.value = selected[select.dataset.paneSelect] || "";
    });
  }

  function updateDirty() {
    dirty = true;
    setStatus("Unsaved changes");
  }

  function syncCurrentEditor(pane) {
    var file = findFile(selected[pane]);
    if (file && editors[pane]) {
      file.content = editors[pane].getValue();
    }
  }

  function openFile(pane, path) {
    if (!editors[pane]) {
      return;
    }
    syncCurrentEditor(pane);
    var file = findFile(path);
    if (!file) {
      return;
    }
    selected[pane] = file.path;
    activePane = pane;
    loadingModel = true;
    editors[pane].setValue(file.content || "");
    loadingModel = false;
    var fileLanguage = languageForPath(file.path);
    monaco.editor.setModelLanguage(
      editors[pane].getModel(),
      fileLanguage ? fileLanguage.id : (file.language || "plaintext")
    );
    document.querySelectorAll("[data-pane-select]").forEach(function (select) {
      if (select.dataset.paneSelect === pane) {
        select.value = file.path;
      }
    });
    var paneHeader = document.querySelector('[data-pane="' + pane + '"] .ide-pane-heading');
    var languageLabel = paneHeader && paneHeader.querySelector(".ide-pane-language");
    var fileType = paneHeader && paneHeader.querySelector(".file-type");
    if (languageLabel) {
      languageLabel.textContent = fileLanguage ? fileLanguage.label : "Text";
    }
    if (fileType) {
      fileType.textContent = fileLanguage ? fileLanguage.label.slice(0, 3).toUpperCase() : "TXT";
    }
    document.querySelectorAll(".ide-file-item").forEach(function (button) {
      button.classList.toggle("active", button.dataset.path === file.path);
    });
    schedulePreview();
  }

  function previewFile(language, pane) {
    var active = findFile(selected[pane]);
    if (active && active.language === language) {
      return active;
    }
    return files.find(function (file) { return file.language === language; }) || null;
  }

  function buildPreview() {
    syncCurrentEditor("html");
    syncCurrentEditor("css");
    syncCurrentEditor("javascript");
    var htmlFile = previewFile("html", "html");
    var cssFile = previewFile("css", "css");
    var jsFile = previewFile("javascript", "javascript");
    var html = htmlFile ? htmlFile.content : "";
    var css = cssFile ? cssFile.content : "";
    var javascript = jsFile ? jsFile.content : "";
    var csp = '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data: blob:; font-src data:; connect-src \'none\'; media-src data:; object-src \'none\'; frame-src \'none\'; form-action \'none\'; base-uri \'none\'">';
    var style = "<style>" + css + "</style>";
    var errorReporter = "<script>window.onerror=function(message,source,line){parent.postMessage({type:'gtpsp-preview-error',message:String(message).slice(0,240),line:line||0},'*');};<\/script>";
    var safeScript = javascript.replace(/<\/script/gi, "<\\/script");
    var script = "<script>" + safeScript + "<\/script>";
    var documentText;

    if (/<html[\s>]/i.test(html)) {
      documentText = html.replace(/<head([^>]*)>/i, function (match) {
        return match + csp + style + errorReporter;
      });
      if (!/<head[\s>]/i.test(html)) {
        documentText = documentText.replace(/<html([^>]*)>/i, function (match) {
          return match + "<head>" + csp + style + errorReporter + "</head>";
        });
      }
      if (/<\/body>/i.test(documentText)) {
        documentText = documentText.replace(/<\/body>/i, script + "</body>");
      } else {
        documentText += script;
      }
    } else {
      documentText = "<!doctype html><html><head>" + csp + style +
        errorReporter + "</head><body>" + html + script + "</body></html>";
    }
    document.getElementById("sandbox-preview").srcdoc = documentText;
    document.getElementById("preview-console").textContent =
      "Preview refreshed. Python and PHP are not executed.";
  }

  function schedulePreview() {
    window.clearTimeout(previewTimer);
    previewTimer = window.setTimeout(buildPreview, 450);
  }

  function focusPane(pane) {
    activePane = pane;
    if (editors[pane]) {
      editors[pane].focus();
    }
  }

  function supportedPath(path) {
    return !!languageForPath(path);
  }

  function extensionForLanguage(language) {
    return {
      html: ".html",
      css: ".css",
      javascript: ".js",
      python: ".py",
      php: ".php"
    }[language] || "";
  }

  function showFallbackEditor() {
    var fallback = document.getElementById("fallback-code");
    if (!fallback) {
      return;
    }
    fallback.hidden = false;
    fallback.value = files.length ? (files[0].content || "") : "";
    fallback.addEventListener("input", function () {
      if (files.length) {
        files[0].content = fallback.value;
      }
      updateDirty();
    });
    var form = document.getElementById("workspace-form");
    if (form) {
      form.addEventListener("submit", function () {
        if (!files.length) {
          setStatus("Create a supported source file before saving.");
          return;
        }
        files[0].content = fallback.value;
        document.getElementById("active-file-name").value = files[0].path;
        document.getElementById("active-file-language").value = files[0].language;
        document.getElementById("active-file-content").value = files[0].content;
        document.getElementById("workspace-files-input").value = JSON.stringify(files);
      });
    }
    var analyzeButton = document.getElementById("analyze-file");
    if (analyzeButton && form) {
      analyzeButton.addEventListener("click", function () {
        document.getElementById("form-action").value = "analyze";
        if (form.requestSubmit) {
          form.requestSubmit();
        } else {
          form.submit();
        }
      });
    }
  }

  function setActiveFileFields(action) {
    var form = document.getElementById("workspace-form");
    var file = findFile(selected[activePane]) || currentLanguageFile(activePane);
    if (!form || !file) {
      setStatus("Create or select a file before saving.");
      return false;
    }
    syncCurrentEditor(activePane);
    document.getElementById("form-action").value = action;
    document.getElementById("active-file-name").value = file.path;
    document.getElementById("active-file-language").value = file.language;
    document.getElementById("active-file-content").value = file.content || "";
    document.getElementById("workspace-files-input").value = JSON.stringify(files);
    return true;
  }

  function submitWorkspace(action) {
    if (!setActiveFileFields(action)) {
      return;
    }
    var form = document.getElementById("workspace-form");
    if (form.requestSubmit) {
      form.requestSubmit();
    } else {
      form.submit();
    }
  }

  function createMonacoEditors() {
    var initialPaths = {
      html: "index.html",
      css: "style.css",
      javascript: "script.js"
    };
    files.forEach(function (entry) {
      var config = languageForPath(entry.path);
      if (config) {
        entry.language = config.id;
      }
    });
    Object.keys(editors).forEach(function (key) { delete editors[key]; });
    ["html", "css", "javascript"].forEach(function (pane) {
      var file = files.find(function (entry) {
        return entry.language === pane;
      }) || files.find(function (entry) {
        var config = languageForPath(entry.path);
        return config && config.pane === pane;
      });
      if (file) {
        selected[pane] = file.path;
      } else if (!mayEdit) {
        selected[pane] = null;
      } else {
        selected[pane] = null;
      }
      var editor = monaco.editor.create(
        document.getElementById("editor-" + pane),
        {
          value: file ? file.content : "",
          language: file ? (languageForPath(file.path) || { id: file.language || "plaintext" }).id : pane,
          theme: theme,
          readOnly: !mayEdit,
          automaticLayout: true,
          lineNumbers: "on",
          minimap: { enabled: false },
          fontSize: 13,
          tabSize: 2,
          wordWrap: "on",
          scrollBeyondLastLine: false,
          roundedSelection: false,
          renderWhitespace: "selection",
          suggestOnTriggerCharacters: true
        }
      );
      editors[pane] = editor;
      editor.onDidFocusEditorText(function () { focusPane(pane); });
      editor.onDidChangeModelContent(function () {
        syncCurrentEditor(pane);
        if (!loadingModel) {
          updateDirty();
        }
        schedulePreview();
      });
      if (!file && mayEdit) {
        selected[pane] = initialPaths[pane];
        files.push({
          path: initialPaths[pane],
          language: pane,
          content: ""
        });
      }
    });
    populateFileSelects();
    renderFileList();
    schedulePreview();
  }

  if (filesLoadFailed) {
    document.getElementById("preview-console").textContent =
      "Saved files could not be loaded. Reload before editing to avoid replacing existing work.";
    return;
  }

  if (typeof window.require !== "function") {
    document.getElementById("preview-console").textContent =
      "The online editor could not load. Check the browser connection and reload.";
    showFallbackEditor();
    return;
  }

  window.require.config({
    paths: { vs: "https://cdn.jsdelivr.net/npm/monaco-editor@0.52.2/min/vs" }
  });
  window.require(["vs/editor/editor.main"], function () {
    createMonacoEditors();

    document.querySelectorAll("[data-pane-select]").forEach(function (select) {
      select.addEventListener("change", function () {
        openFile(select.dataset.paneSelect, select.value);
      });
    });

    var reviewCommentDialog = document.getElementById("review-comment-dialog");
    var addReviewCommentButton = document.getElementById("add-review-comment");
    var addFileCommentButton = document.getElementById("add-file-comment");
    function openReviewComment(fileOnly) {
        var file = findFile(selected[activePane]);
        var editor = editors[activePane];
        var selection = editor ? editor.getSelection() : null;
        var startLine = !fileOnly && selection ? selection.startLineNumber : "";
        var endLine = !fileOnly && selection ? selection.endLineNumber : "";
        document.getElementById("review-file-path").value = file ? file.path : "";
        document.getElementById("review-line-start").value = startLine;
        document.getElementById("review-line-end").value = endLine;
        document.getElementById("review-comment-location").textContent = file
          ? file.path + (startLine ? " · lines " + startLine + "-" + endLine : " · file comment")
          : "Overall solution comment";
        document.getElementById("review-comment-body").value = "";
        reviewCommentDialog.showModal();
        document.getElementById("review-comment-body").focus();
    }
    if (reviewCommentDialog && addReviewCommentButton) {
      addReviewCommentButton.addEventListener("click", function () {
        openReviewComment(false);
      });
      if (addFileCommentButton) {
        addFileCommentButton.addEventListener("click", function () {
          openReviewComment(true);
        });
      }
      document.getElementById("cancel-review-comment").addEventListener("click", function () {
        reviewCommentDialog.close();
      });
    }

    var query = new URLSearchParams(window.location.search);
    var requestedFile = query.get("file");
    var requestedLine = Number(query.get("line")) || 0;
    if (requestedFile && findFile(requestedFile)) {
      var config = languageForPath(requestedFile);
      var pane = config ? config.pane : activePane;
      openFile(pane, requestedFile);
      if (requestedLine > 0 && editors[pane]) {
        editors[pane].revealLineInCenter(requestedLine);
        editors[pane].setPosition({ lineNumber: requestedLine, column: 1 });
      }
    }

    document.getElementById("refresh-preview").addEventListener("click", buildPreview);
    document.getElementById("theme-toggle").addEventListener("click", function () {
      theme = theme === "vs-dark" ? "vs" : "vs-dark";
      monaco.editor.setTheme(theme);
      shell.classList.toggle("ide-light", theme === "vs");
      document.getElementById("theme-toggle").textContent =
        theme === "vs-dark" ? "Light theme" : "Dark theme";
    });
    document.getElementById("fullscreen-toggle").addEventListener("click", function () {
      if (!document.fullscreenElement) {
        shell.requestFullscreen();
      } else {
        document.exitFullscreen();
      }
    });
    document.addEventListener("fullscreenchange", function () {
      document.getElementById("fullscreen-toggle").textContent =
        document.fullscreenElement ? "Exit full screen" : "Full screen";
    });
    document.querySelectorAll('[data-rail="files"]').forEach(function (button) {
      button.addEventListener("click", function () {
        shell.classList.toggle("files-open");
        button.classList.toggle("active", shell.classList.contains("files-open"));
      });
    });
    var formatButton = document.getElementById("format-active");
    if (formatButton) {
      formatButton.addEventListener("click", function () {
        if (editors[activePane]) {
          var action = editors[activePane].getAction("editor.action.formatDocument");
          if (action) {
            action.run().catch(function () {
              setStatus("Formatting is not available for this language.");
            });
          } else {
            setStatus("Formatting is not available for this language.");
          }
        }
      });
    }
    var findButton = document.getElementById("find-active");
    if (findButton) {
      findButton.addEventListener("click", function () {
        if (editors[activePane]) {
          editors[activePane].trigger("toolbar", "actions.find", null);
        }
      });
    }
    var gotoLineButton = document.getElementById("goto-line");
    if (gotoLineButton) {
      gotoLineButton.addEventListener("click", function () {
        if (editors[activePane]) {
          editors[activePane].trigger("toolbar", "editor.action.gotoLine", null);
        }
      });
    }
    var newFileButton = document.getElementById("new-file");
    if (newFileButton) {
      newFileButton.addEventListener("click", function () {
        var dialog = document.getElementById("new-file-dialog");
        document.getElementById("new-file-path").value = "";
        document.getElementById("new-file-language").value = "html";
        dialog.showModal();
        document.getElementById("new-file-path").focus();
      });
    }
    document.getElementById("new-file-language").addEventListener("change", function () {
      var pathInput = document.getElementById("new-file-path");
      var path = pathInput.value.trim();
      if (path) {
        var slash = path.lastIndexOf("/");
        var dot = path.lastIndexOf(".");
        if (dot > slash) {
          path = path.slice(0, dot);
        }
        pathInput.value = path + extensionForLanguage(this.value);
      }
    });
    document.getElementById("new-file-dialog").addEventListener("close", function () {
      if (this.returnValue !== "create") {
        return;
      }
      var path = document.getElementById("new-file-path").value.trim().replace(/\\/g, "/");
      var requestedLanguage = document.getElementById("new-file-language").value;
      if (!path) {
        setStatus("Enter a name for the new file.");
        return;
      }
      var language = languageForPath(path);
      if (!language && requestedLanguage) {
        var slash = path.lastIndexOf("/");
        var dot = path.lastIndexOf(".");
        if (dot > slash) {
          path = path.slice(0, dot);
        }
        path += extensionForLanguage(requestedLanguage);
        language = languageForPath(path);
      }
      if (!language || language.id !== requestedLanguage ||
          path.split("/").some(function (part) { return !part || part === "." || part === ".."; })) {
        setStatus("Use a safe relative path and a supported file extension.");
        return;
      }
      if (files.some(function (file) { return file.path.toLowerCase() === path.toLowerCase(); })) {
        setStatus("A file with that path already exists.");
        return;
      }
      files.push({ path: path, language: language.id, content: "" });
      populateFileSelects();
      renderFileList();
      openFile(language.pane, path);
      shell.classList.add("files-open");
      updateDirty();
    });
    var renameButton = document.getElementById("rename-file");
    if (renameButton) {
      renameButton.addEventListener("click", function () {
        var file = findFile(selected[activePane]);
        if (!file) { return; }
        var path = window.prompt("New file path", file.path);
        if (!path) { return; }
        path = path.trim().replace(/\\/g, "/");
        if (!supportedPath(path) || path.split("/").some(function (part) { return !part || part === "." || part === ".."; })) {
          setStatus("Use a safe relative path and a supported file extension.");
          return;
        }
        if (files.some(function (item) { return item !== file && item.path.toLowerCase() === path.toLowerCase(); })) {
          setStatus("A file with that path already exists.");
          return;
        }
        var oldPane = activePane;
        var newPane = languageForPath(path).pane;
        file.path = path;
        file.language = languageForPath(path).id;
        if (oldPane !== newPane) {
          selected[oldPane] = null;
          editors[oldPane].setValue("");
        }
        populateFileSelects();
        renderFileList();
        openFile(newPane, path);
        updateDirty();
      });
    }
    var deleteButton = document.getElementById("delete-file");
    if (deleteButton) {
      deleteButton.addEventListener("click", function () {
        var file = findFile(selected[activePane]);
        if (!file || files.length < 2) {
          setStatus("Keep at least one source file in the solution.");
          return;
        }
        if (!window.confirm("Delete " + file.path + " from the next saved version?")) {
          return;
        }
        files = files.filter(function (item) { return item !== file; });
        selected[activePane] = null;
        populateFileSelects();
        renderFileList();
        var replacement = files.find(function (item) {
          return item.language === activePane;
        });
        if (replacement) {
          openFile(activePane, replacement.path);
        } else {
          editors[activePane].setValue("");
        }
        updateDirty();
        schedulePreview();
      });
    }
    var analyzeButton = document.getElementById("analyze-file");
    if (analyzeButton) {
      analyzeButton.addEventListener("click", function () {
        submitWorkspace("analyze");
      });
      var saveButton = document.getElementById("save-workspace");
      saveButton.addEventListener("click", function () {
        document.getElementById("form-action").value = "save_workspace";
      });
    }
    document.getElementById("workspace-form") &&
      document.getElementById("workspace-form").addEventListener("submit", function () {
        setActiveFileFields(document.getElementById("form-action").value);
      });
    document.addEventListener("keydown", function (event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s" && mayEdit) {
        event.preventDefault();
        submitWorkspace("save_workspace");
      }
    });
    window.addEventListener("beforeunload", function (event) {
      if (dirty) {
        event.preventDefault();
        event.returnValue = "";
      }
    });
  }, function () {
    document.getElementById("preview-console").textContent =
      "The editor service could not be loaded. Your saved versions remain available.";
    showFallbackEditor();
  });

  window.addEventListener("message", function (event) {
    var frame = document.getElementById("sandbox-preview");
    if (event.source !== frame.contentWindow || !event.data ||
        event.data.type !== "gtpsp-preview-error") {
      return;
    }
    var message = String(event.data.message || "Preview runtime error").slice(0, 240);
    var line = Number(event.data.line) || 0;
    document.getElementById("preview-console").textContent =
      "Preview error" + (line ? " at line " + line : "") + ": " + message;
  });
})();
