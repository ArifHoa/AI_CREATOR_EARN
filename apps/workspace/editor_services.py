import json

from services.security.code_review import SourceArchiveError, validate_source_path


MAX_EDITOR_FILE_BYTES = 1024 * 1024
MAX_EDITOR_WORKSPACE_BYTES = 5 * 1024 * 1024
MAX_EDITOR_FILES = 50
LANGUAGE_BY_SUFFIX = {
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".js": "javascript",
    ".py": "python",
    ".php": "php",
}


def parse_workspace_files(raw_files):
    if not isinstance(raw_files, str):
        raise SourceArchiveError("The complete workspace must be text.")
    try:
        raw_size = len(raw_files.encode("utf-8"))
    except UnicodeEncodeError as error:
        raise SourceArchiveError("The complete workspace contains invalid text.") from error
    if raw_size > MAX_EDITOR_WORKSPACE_BYTES:
        raise SourceArchiveError("The complete workspace exceeds the 5 MB limit.")
    try:
        entries = json.loads(raw_files)
    except (TypeError, ValueError) as error:
        raise SourceArchiveError("The editor could not read the submitted files.") from error
    if not isinstance(entries, list) or not entries or len(entries) > MAX_EDITOR_FILES:
        raise SourceArchiveError(
            f"Submit between 1 and {MAX_EDITOR_FILES} workspace files."
        )

    files = []
    seen_paths = set()
    total_size = 0
    for entry in entries:
        if not isinstance(entry, dict):
            raise SourceArchiveError("Each workspace file must be an object.")
        raw_path = entry.get("path", "")
        if not isinstance(raw_path, str):
            raise SourceArchiveError("Each workspace file must have a text path.")
        path = validate_source_path(raw_path)
        content = entry.get("content")
        if not isinstance(content, str):
            raise SourceArchiveError(f"{path}: file content must be text.")
        suffix = "." + path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
        language = LANGUAGE_BY_SUFFIX.get(suffix)
        if language is None:
            raise SourceArchiveError(
                f"{path}: use an HTML, CSS, JavaScript, Python, or PHP file extension."
            )
        normalized_key = path.casefold()
        if normalized_key in seen_paths:
            raise SourceArchiveError(f"{path}: duplicate file paths are not allowed.")
        seen_paths.add(normalized_key)
        try:
            size = len(content.encode("utf-8"))
        except UnicodeEncodeError as error:
            raise SourceArchiveError(f"{path}: file contains invalid text.") from error
        if size > MAX_EDITOR_FILE_BYTES:
            raise SourceArchiveError(f"{path}: file exceeds the 1 MB limit.")
        total_size += size
        if total_size > MAX_EDITOR_WORKSPACE_BYTES:
            raise SourceArchiveError("The complete workspace exceeds the 5 MB limit.")
        files.append({
            "path": path,
            "language": language,
            "content": content,
        })
    return files


def workspace_files_from_version(version):
    if version is None:
        return []
    version_files = list(
        version.solution_files.order_by("path").values("path", "language", "content")
    )
    if version_files:
        return version_files
    return list(
        version.artifacts.order_by("path").values("path", "language", "content")
    )
