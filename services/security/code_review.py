import ast
import ntpath
import re
import stat
import zipfile
import zlib
from html.parser import HTMLParser
from pathlib import PurePosixPath


MAX_ARCHIVE_SIZE = 20 * 1024 * 1024
MAX_ARCHIVE_ENTRIES = 500
MAX_SOURCE_FILE_SIZE = 1024 * 1024
MAX_TOTAL_SOURCE_SIZE = 20 * 1024 * 1024
MAX_FINDINGS = 250

SOURCE_SUFFIXES = {
    ".c",
    ".cc",
    ".cpp",
    ".cs",
    ".css",
    ".cjs",
    ".go",
    ".h",
    ".hpp",
    ".html",
    ".htm",
    ".ini",
    ".java",
    ".js",
    ".json",
    ".jsx",
    ".kt",
    ".lua",
    ".log",
    ".markdown",
    ".md",
    ".mjs",
    ".php",
    ".py",
    ".rb",
    ".rs",
    ".scala",
    ".sass",
    ".sh",
    ".sql",
    ".rst",
    ".swift",
    ".scss",
    ".toml",
    ".ts",
    ".tsx",
    ".txt",
    ".xml",
    ".yaml",
    ".yml",
    ".less",
    ".adoc",
    ".cfg",
    ".conf",
    ".csv",
    ".properties",
    ".tsv",
}
SOURCE_FILENAMES = {
    ".dockerignore",
    ".editorconfig",
    ".gitignore",
    "changelog",
    "dockerfile",
    "license",
    "makefile",
    "readme",
}
BINARY_SUFFIXES = {
    ".7z",
    ".avif",
    ".bmp",
    ".doc",
    ".docx",
    ".gif",
    ".gz",
    ".ico",
    ".jpeg",
    ".jpg",
    ".mp3",
    ".mp4",
    ".odt",
    ".pdf",
    ".png",
    ".ppt",
    ".pptx",
    ".rar",
    ".sqlite",
    ".sqlite3",
    ".tar",
    ".webp",
    ".xls",
    ".xlsx",
    ".zip",
}
SKIPPED_DIRECTORIES = {
    ".git",
    ".next",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "venv",
    "vendor",
}
PLACEHOLDER_FRAGMENTS = (
    "change_me",
    "changeme",
    "example",
    "dummy",
    "placeholder",
    "replace",
    "sample",
    "test",
    "your_",
    "${",
)

SECRET_PATTERN = re.compile(
    r"""(?i)(?<![A-Za-z0-9])[A-Za-z0-9_-]*(?:api[_-]?key|secret(?:[_-]?key)?|password|passwd|token|access[_-]?token|private[_-]?key)\s*[:=]\s*(?:(?P<quote>['"])(?P<quoted_value>[^'"\r\n]{8,})(?P=quote)|(?P<unquoted_value>[^#\r\n]{8,}))"""
)
PATTERNS = (
    (
        "dynamic-evaluation",
        "High",
        "Dynamic code evaluation",
        re.compile(r"\b(?:eval|exec)\s*\(|\bnew\s+Function\s*\(", re.IGNORECASE),
        "Dynamic evaluation can execute input as code.",
        "Remove dynamic evaluation or strictly validate data and use a safe parser.",
    ),
    (
        "shell-true",
        "High",
        "Shell-enabled process call",
        re.compile(r"\bshell\s*=\s*True\b", re.IGNORECASE),
        "A process is configured to invoke a shell; untrusted arguments can become commands.",
        "Pass an argument list to the process API and keep shell invocation disabled.",
    ),
    (
        "pickle",
        "High",
        "Unsafe object deserialization",
        re.compile(r"\bpickle\.(?:load|loads)\s*\(", re.IGNORECASE),
        "Loading untrusted pickle data can execute code during deserialization.",
        "Do not deserialize untrusted pickle data; use a data-only format and validate its schema.",
    ),
    (
        "unsafe-yaml",
        "High",
        "Potentially unsafe YAML loader",
        re.compile(r"\byaml\.load\s*\(", re.IGNORECASE),
        "A YAML loader may construct arbitrary Python objects.",
        "Use yaml.safe_load and validate the resulting data.",
    ),
    (
        "sql-interpolation",
        "High",
        "Possible SQL string interpolation",
        re.compile(
            r"\b(?:execute|executemany)\s*\(\s*f[\"']|"
            r"\b(?:execute|executemany)\s*\([^,\n]{0,200}\.format\s*\(",
            re.IGNORECASE,
        ),
        "SQL may be assembled from interpolated strings.",
        "Use parameterized queries and pass values separately from the SQL statement.",
    ),
    (
        "insecure-tls",
        "Medium",
        "TLS certificate verification disabled",
        re.compile(r"\bverify\s*=\s*False\b", re.IGNORECASE),
        "Disabling TLS verification makes connections vulnerable to interception.",
        "Enable certificate verification and configure trusted certificates correctly.",
    ),
    (
        "debug-enabled",
        "High",
        "Debug mode enabled",
        re.compile(r"\bDEBUG\s*=\s*True\b", re.IGNORECASE),
        "Debug mode can expose sensitive diagnostic information.",
        "Disable debug mode in deployed environments and load it from safe environment configuration.",
    ),
    (
        "wildcard-hosts",
        "Medium",
        "Wildcard host configuration",
        re.compile(
            r"\bALLOWED_HOSTS\s*=\s*\[[^\]\r\n]*['\"]\*['\"]",
            re.IGNORECASE,
        ),
        "Accepting every host can make host-header attacks easier.",
        "Allow only the hostnames required by the deployment.",
    ),
    (
        "dom-html-injection",
        "High",
        "Direct HTML injection sink",
        re.compile(
            r"(?:\.(?:innerHTML|outerHTML)\s*=|"
            r"\.insertAdjacentHTML\s*\(|dangerouslySetInnerHTML\s*=)",
            re.IGNORECASE,
        ),
        "Directly assigning HTML can create cross-site scripting if the value is untrusted.",
        "Prefer textContent or safely escape and sanitize untrusted HTML.",
    ),
    (
        "weak-hash",
        "Medium",
        "Weak hash algorithm",
        re.compile(r"\bhashlib\.(?:md5|sha1)\s*\(", re.IGNORECASE),
        "MD5 and SHA-1 are not suitable for security-sensitive hashing.",
        "Use a modern cryptographic hash for integrity, or a password-hashing algorithm for passwords.",
    ),
    (
        "os-system",
        "Medium",
        "Shell command invocation",
        re.compile(r"\bos\.system\s*\(", re.IGNORECASE),
        "Shell command invocation can be unsafe when any part of the command is untrusted.",
        "Use a process API with an argument list and validate all inputs.",
    ),
)
WEB_PATTERNS = {
    ".js": (
        (
            "document-write",
            "Medium",
            "Document.write usage",
            re.compile(r"\bdocument\.write(?:ln)?\s*\(", re.IGNORECASE),
            "document.write can replace the page or create an injection sink.",
            "Build DOM nodes with createElement/textContent instead of writing HTML strings.",
        ),
        (
            "wildcard-postmessage",
            "High",
            "postMessage uses a wildcard target origin",
            re.compile(
                r"\.postMessage\s*\([^)]{0,200},\s*['\"]\*['\"]\s*\)",
                re.IGNORECASE,
            ),
            "A wildcard target origin can send sensitive messages to an unintended window.",
            "Use the exact trusted origin and validate event.origin in the message receiver.",
        ),
        (
            "browser-token-storage",
            "Medium",
            "Sensitive token stored in browser storage",
            re.compile(
                r"\b(?:localStorage|sessionStorage)\.setItem\s*\(\s*['\"][^'\"]*"
                r"(?:token|auth|password|secret)[^'\"]*['\"]",
                re.IGNORECASE,
            ),
            "JavaScript-accessible storage can be read if an XSS vulnerability is present.",
            "Prefer secure, HttpOnly cookies for session credentials where the application architecture allows it.",
        ),
        (
            "insecure-web-request",
            "High",
            "Insecure HTTP or WebSocket URL",
            re.compile(
                r"\b(?:fetch|axios\.(?:get|post|put|delete)|new\s+WebSocket)\s*"
                r"\(\s*['\"](?:http|ws)://",
                re.IGNORECASE,
            ),
            "An unencrypted endpoint can expose or alter traffic in transit.",
            "Use HTTPS or WSS endpoints and validate server certificates.",
        ),
    ),
    ".css": (
        (
            "insecure-css-import",
            "Medium",
            "Stylesheet imported over HTTP",
            re.compile(r"@import\s+(?:url\()?['\"]?http://", re.IGNORECASE),
            "An HTTP stylesheet can be intercepted or modified in transit.",
            "Serve stylesheets over HTTPS or bundle trusted styles locally.",
        ),
        (
            "insecure-css-resource",
            "Medium",
            "CSS resource loaded over HTTP",
            re.compile(r"url\(\s*['\"]?http://", re.IGNORECASE),
            "An HTTP image, font, or other CSS resource can be intercepted or blocked on HTTPS pages.",
            "Use an HTTPS resource URL or serve the asset locally.",
        ),
        (
            "legacy-css-expression",
            "Medium",
            "Legacy CSS expression() usage",
            re.compile(r"\bexpression\s*\(", re.IGNORECASE),
            "The legacy expression() construct is unsafe and unsupported in modern browsers.",
            "Remove expression() and use standard CSS properties or JavaScript with validated inputs.",
        ),
    ),
}


class SourceArchiveError(ValueError):
    pass


def _safe_member_name(name):
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if (
        not normalized
        or "\x00" in normalized
        or normalized.startswith("/")
        or ntpath.splitdrive(normalized)[0]
        or ".." in path.parts
    ):
        raise SourceArchiveError("The ZIP contains an unsafe file path.")
    return path


def validate_source_path(name):
    normalized = name.strip().replace("\\", "/")
    path = PurePosixPath(normalized)
    segments = normalized.split("/")
    windows_reserved = {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{number}" for number in range(1, 10)),
        *(f"LPT{number}" for number in range(1, 10)),
    }
    if (
        not normalized
        or len(normalized) > 1024
        or "\x00" in normalized
        or any(ord(character) < 32 for character in normalized)
        or normalized.startswith("/")
        or ntpath.splitdrive(normalized)[0]
        or any(segment in {"", ".", ".."} for segment in segments)
        or any(any(character in segment for character in '<>:"|?*') for segment in segments)
        or any(segment.endswith((" ", ".")) for segment in segments)
        or any(segment.split(".", 1)[0].upper() in windows_reserved for segment in segments)
    ):
        raise SourceArchiveError("Enter a safe relative file path.")
    return path.as_posix()


def _is_excluded_directory(path):
    return any(part.lower() in SKIPPED_DIRECTORIES for part in path.parts[:-1])


def _is_known_text_file(path):
    filename = path.name.lower()
    return (
        path.suffix.lower() in SOURCE_SUFFIXES
        or filename in SOURCE_FILENAMES
        or filename.startswith(".env")
    )


def _looks_like_text(raw):
    if b"\x00" in raw:
        return False
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return False
    return not any(
        ord(character) < 32 and character not in "\t\n\r\f"
        for character in text
    )


def _is_placeholder(value):
    normalized = value.strip().lower()
    return any(fragment in normalized for fragment in PLACEHOLDER_FRAGMENTS)


def _finding(path, line, rule_id, severity, title, detail, recommendation):
    return {
        "path": path,
        "line": line,
        "rule_id": rule_id,
        "severity": severity,
        "title": title,
        "detail": detail,
        "recommendation": recommendation,
    }


def _scan_html(path, source):
    findings = []

    def add(line, rule_id, severity, title, detail, recommendation):
        findings.append(
            _finding(
                path=path,
                line=line,
                rule_id=rule_id,
                severity=severity,
                title=title,
                detail=detail,
                recommendation=recommendation,
            )
        )

    class ReviewHTMLParser(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.has_html = False
            self.has_title = False
            self.has_viewport = False

        def handle_starttag(self, tag, raw_attributes):
            tag = tag.lower()
            attributes = {
                name.lower(): (value or "")
                for name, value in raw_attributes
            }
            line = self.getpos()[0]

            if tag == "html":
                self.has_html = True
                if not attributes.get("lang"):
                    add(
                        line,
                        "html-missing-language",
                        "Low",
                        "HTML language is not declared",
                        "Assistive technology and search engines may not identify the page language.",
                        "Add the correct lang attribute to the root <html> element.",
                    )
            elif tag == "title":
                self.has_title = True
            elif tag == "meta" and attributes.get("name", "").lower() == "viewport":
                self.has_viewport = True

            for name, value in attributes.items():
                if len(name) > 2 and name.startswith("on"):
                    add(
                        line,
                        "html-inline-event-handler",
                        "Medium",
                        "Inline JavaScript event handler",
                        "Inline handlers make Content Security Policy harder to enforce and can become an injection sink.",
                        "Move the handler into a script and register it with addEventListener.",
                    )
                if name in {"href", "src", "action", "formaction", "xlink:href"}:
                    if value.strip().lower().startswith("javascript:"):
                        add(
                            line,
                            "html-javascript-url",
                            "High",
                            "javascript: URL in HTML",
                            "A javascript: URL can execute script when activated.",
                            "Use a normal URL and attach behavior with addEventListener.",
                        )
                    elif value.strip().lower().startswith("http://") and tag in {
                        "script",
                        "link",
                    }:
                        add(
                            line,
                            "html-insecure-resource",
                            "High",
                            "External resource loaded over HTTP",
                            "An unencrypted script or stylesheet can be intercepted or modified.",
                            "Use HTTPS or serve the resource from the same trusted origin.",
                        )

            if tag == "img" and "alt" not in attributes:
                add(
                    line,
                    "html-image-missing-alt",
                    "Low",
                    "Image has no alt attribute",
                    "Screen readers cannot convey the image's purpose.",
                    "Add descriptive alt text, or alt=\"\" for a decorative image.",
                )
            if tag == "a" and attributes.get("target", "").lower() == "_blank":
                rel_values = set(attributes.get("rel", "").lower().split())
                if "noopener" not in rel_values:
                    add(
                        line,
                        "html-target-blank-without-noopener",
                        "Medium",
                        "New-tab link lacks rel=noopener",
                        "The opened page may be able to access the originating window.",
                        "Add rel=\"noopener noreferrer\" to links using target=\"_blank\".",
                    )
            if tag == "iframe" and "sandbox" not in attributes:
                add(
                    line,
                    "html-iframe-without-sandbox",
                    "Medium",
                    "Iframe has no sandbox restrictions",
                    "Embedded content receives browser capabilities that may not be required.",
                    "Add the least-permissive sandbox attributes needed by the embedded content.",
                )
            if tag == "script" and attributes.get("src", "").startswith("https://"):
                if not attributes.get("integrity"):
                    add(
                        line,
                        "html-external-script-without-integrity",
                        "Low",
                        "External script has no Subresource Integrity",
                        "A changed third-party script can run with the page's privileges.",
                        "Pin a trusted script version and use Subresource Integrity where supported, or host it yourself.",
                    )

    parser = ReviewHTMLParser()
    parser.feed(source)
    parser.close()
    if parser.has_html and not parser.has_title:
        add(
            1,
            "html-missing-title",
            "Low",
            "HTML page has no title element",
            "The browser tab and search results may not identify the page.",
            "Add a descriptive <title> element inside <head>.",
        )
    if parser.has_html and not parser.has_viewport:
        add(
            1,
            "html-missing-viewport",
            "Low",
            "Responsive viewport is not declared",
            "Mobile browsers may render the page at a desktop-sized viewport.",
            "Add a standard width=device-width viewport meta tag.",
        )
    return findings


def _scan_source(path, source):
    findings = []

    def add(match, rule):
        if len(findings) >= MAX_FINDINGS:
            return
        rule_id, severity, title, _pattern, detail, recommendation = rule
        findings.append(
            _finding(
                path=path,
                line=source.count("\n", 0, match.start()) + 1,
                rule_id=rule_id,
                severity=severity,
                title=title,
                detail=detail,
                recommendation=recommendation,
            )
        )

    for match in SECRET_PATTERN.finditer(source):
        if len(findings) >= MAX_FINDINGS:
            break
        value = (match.group("quoted_value") or match.group("unquoted_value")).strip()
        if len(re.sub(r"\s+", "", value)) >= 8 and not _is_placeholder(value):
            findings.append(
                _finding(
                    path=path,
                    line=source.count("\n", 0, match.start()) + 1,
                    rule_id="possible-hardcoded-secret",
                    severity="High",
                    title="Possible hard-coded credential",
                    detail="A credential-like value appears to be written directly in source. Its value is hidden.",
                    recommendation="Remove it from source, rotate it if real, and load it from a secret manager or environment.",
                )
            )

    for rule in PATTERNS:
        for match in rule[3].finditer(source):
            add(match, rule)
            if len(findings) >= MAX_FINDINGS:
                break
        if len(findings) >= MAX_FINDINGS:
            break

    suffix = PurePosixPath(path).suffix.lower()
    if suffix in {".js", ".jsx", ".mjs", ".cjs", ".tsx"}:
        web_rules = WEB_PATTERNS[".js"]
    elif suffix in {".css", ".scss", ".sass", ".less"}:
        web_rules = WEB_PATTERNS[".css"]
    else:
        web_rules = ()
    for rule in web_rules:
        for match in rule[3].finditer(source):
            add(match, rule)
            if len(findings) >= MAX_FINDINGS:
                break
        if len(findings) >= MAX_FINDINGS:
            break

    if suffix in {".html", ".htm"} and len(findings) < MAX_FINDINGS:
        findings.extend(_scan_html(path, source)[: MAX_FINDINGS - len(findings)])

    if suffix == ".py" and len(findings) < MAX_FINDINGS:
        try:
            ast.parse(source, filename=path)
        except SyntaxError as error:
            findings.append(
                _finding(
                    path=path,
                    line=error.lineno or 1,
                    rule_id="python-syntax-error",
                    severity="High",
                    title="Python syntax error",
                    detail=error.msg,
                    recommendation="Fix the syntax error and run the project's test suite.",
                )
            )

    return findings


def _scan_python_functions(path, source):
    findings = []
    try:
        tree = ast.parse(source, filename=path)
    except SyntaxError:
        return findings

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue

        function_name = node.name
        function_source = ast.get_source_segment(source, node) or ""
        function_start = node.lineno

        risky_calls = []
        has_bare_except = False
        has_assert = False
        for child in ast.walk(node):
            if isinstance(child, ast.ExceptHandler) and child.type is None:
                has_bare_except = True
            if isinstance(child, ast.Assert):
                has_assert = True
            if isinstance(child, ast.Call):
                call_name = ""
                if isinstance(child.func, ast.Name):
                    call_name = child.func.id
                elif isinstance(child.func, ast.Attribute):
                    call_name = child.func.attr
                if call_name in {"eval", "exec", "system"}:
                    risky_calls.append(call_name)

        if risky_calls:
            findings.append(
                _finding(
                    path=path,
                    line=function_start,
                    rule_id="risky-function-call",
                    severity="High",
                    title=f"Weak function: {function_name}",
                    detail=f"The function uses risky call(s): {', '.join(sorted(set(risky_calls)))}.",
                    recommendation="Avoid eval/exec/system calls. Replace them with validated parsers or argument-list APIs.",
                )
            )
        if has_bare_except:
            findings.append(
                _finding(
                    path=path,
                    line=function_start,
                    rule_id="bare-except",
                    severity="Medium",
                    title=f"Weak error handling: {function_name}",
                    detail="The function catches every exception with a bare except clause.",
                    recommendation="Catch specific exceptions and preserve the error for logging or a safe user response.",
                )
            )
        if has_assert:
            findings.append(
                _finding(
                    path=path,
                    line=function_start,
                    rule_id="assert-for-validation",
                    severity="Medium",
                    title=f"Weak validation: {function_name}",
                    detail="The function uses assertions, which are not reliable for input or security validation.",
                    recommendation="Use explicit validation and raise appropriate validation or security exceptions.",
                )
            )
        if not node.args.args and not ast.get_docstring(node, clean=True) and len(function_source.splitlines()) <= 2:
            continue

    return findings[:MAX_FINDINGS]


def scan_source_text(path, source):
    clean_path = validate_source_path(path)
    if len(source.encode("utf-8")) > MAX_SOURCE_FILE_SIZE:
        raise SourceArchiveError("Pasted code exceeds the 1 MB limit.")

    findings = _scan_source(clean_path, source)
    if PurePosixPath(clean_path).suffix.lower() == ".py":
        existing = {finding["rule_id"] for finding in findings}
        for finding in _scan_python_functions(clean_path, source):
            if finding["rule_id"] not in existing:
                findings.append(finding)

    return {
        "scanned_files": 1,
        "skipped_files": 0,
        "scanned_file_paths": [clean_path],
        "scanned_file_results": [{
            "path": clean_path,
            "has_findings": bool(findings),
        }],
        "skipped_file_details": [],
        "findings": findings[:MAX_FINDINGS],
        "findings_truncated": len(findings) > MAX_FINDINGS,
    }


def scan_source_archive(uploaded_file):
    if uploaded_file.size > MAX_ARCHIVE_SIZE:
        raise SourceArchiveError("ZIP file exceeds the 20 MB limit.")

    findings = []
    scanned_files = 0
    skipped_files = 0
    skipped_file_details = []
    scanned_file_paths = []
    scanned_file_results = []
    total_source_size = 0
    findings_truncated = False

    def skip_file(path, reason):
        nonlocal skipped_files
        skipped_files += 1
        skipped_file_details.append({"path": path.as_posix(), "reason": reason})

    try:
        uploaded_file.seek(0)
        with zipfile.ZipFile(uploaded_file) as archive:
            entries = archive.infolist()
            if not entries:
                raise SourceArchiveError("The ZIP archive is empty.")
            if len(entries) > MAX_ARCHIVE_ENTRIES:
                raise SourceArchiveError(
                    f"The ZIP contains more than {MAX_ARCHIVE_ENTRIES} entries."
                )

            for entry in entries:
                path = _safe_member_name(entry.filename)
                mode = entry.external_attr >> 16
                if stat.S_ISLNK(mode):
                    raise SourceArchiveError(
                        "The ZIP contains a symbolic link; remove it and try again."
                    )
                if entry.is_dir():
                    continue
                if entry.flag_bits & 0x1:
                    skip_file(path, "Encrypted files cannot be read.")
                    continue
                if _is_excluded_directory(path):
                    skip_file(
                        path,
                        "Dependency or generated-output directory is excluded.",
                    )
                    continue
                if path.suffix.lower() in BINARY_SUFFIXES:
                    skip_file(
                        path,
                        "Binary document or media format is not supported.",
                    )
                    continue
                if len(findings) >= MAX_FINDINGS:
                    findings_truncated = True
                    skip_file(
                        path,
                        "The report finding limit was reached before this file was analyzed.",
                    )
                    continue
                if entry.file_size > MAX_SOURCE_FILE_SIZE:
                    skip_file(path, "File exceeds the 1 MB per-file scan limit.")
                    continue
                if total_source_size + entry.file_size > MAX_TOTAL_SOURCE_SIZE:
                    skip_file(path, "The 20 MB total text scan limit was reached.")
                    continue
                if entry.file_size > max(entry.compress_size, 1) * 200:
                    skip_file(
                        path,
                        "Unusually high compression ratio; file was not read.",
                    )
                    continue

                with archive.open(entry) as source_file:
                    raw = source_file.read(MAX_SOURCE_FILE_SIZE + 1)
                if len(raw) > MAX_SOURCE_FILE_SIZE:
                    skip_file(path, "File exceeds the 1 MB per-file scan limit.")
                    continue
                if not _is_known_text_file(path) and not _looks_like_text(raw):
                    skip_file(path, "File is binary or not UTF-8 text.")
                    continue
                source = raw.decode("utf-8-sig", errors="replace")
                total_source_size += len(raw)
                scanned_files += 1
                scanned_file_paths.append(path.as_posix())
                file_findings = _scan_source(path.as_posix(), source)
                available_findings = MAX_FINDINGS - len(findings)
                if (
                    len(file_findings) > available_findings
                    or len(file_findings) >= MAX_FINDINGS
                ):
                    findings_truncated = True
                findings.extend(file_findings[:available_findings])
                scanned_file_results.append(
                    {
                        "path": path.as_posix(),
                        "has_findings": bool(file_findings),
                    }
                )
    except SourceArchiveError:
        raise
    except (
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        RuntimeError,
        EOFError,
        NotImplementedError,
        zlib.error,
    ) as error:
        raise SourceArchiveError(
            "The ZIP could not be read. Check that it is a valid, unencrypted ZIP."
        ) from error

    return {
        "scanned_files": scanned_files,
        "skipped_files": skipped_files,
        "scanned_file_paths": scanned_file_paths,
        "scanned_file_results": scanned_file_results,
        "skipped_file_details": skipped_file_details,
        "findings": findings,
        "findings_truncated": findings_truncated,
    }
