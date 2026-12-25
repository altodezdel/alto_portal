import hashlib
import uuid
from pathlib import Path
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

ALLOWED_EXTENSIONS = {
    "pdf", "png", "jpg", "jpeg", "webp", "zip", "doc", "docx", "svg"
}

EXTENSION_TO_MIME = {
    "pdf": "application/pdf",
    "png": "image/png",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "webp": "image/webp",
    "zip": "application/zip",
    "doc": "application/msword",
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "svg": "image/svg+xml",
}


def allowed_file(filename: str) -> bool:
    if not filename or "." not in filename:
        return False
    ext = filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_EXTENSIONS


def save_request_file(
    file_storage: FileStorage,
    target_dir: Path,
    kind: str,
) -> dict:
    original_name = secure_filename(file_storage.filename or "")
    if not allowed_file(original_name):
        raise ValueError("Unsupported file type.")

    ext = original_name.rsplit(".", 1)[1].lower()
    stored_name = f"{kind}_{uuid.uuid4().hex}.{ext}"
    target_dir.mkdir(parents=True, exist_ok=True)
    destination = target_dir / stored_name

    hasher = hashlib.sha256()
    size_bytes = 0

    with destination.open("wb") as out:
        while True:
            chunk = file_storage.stream.read(65536)
            if not chunk:
                break
            size_bytes += len(chunk)
            hasher.update(chunk)
            out.write(chunk)

    return {
        "original_name": original_name,
        "stored_name": stored_name,
        "mime_type": file_storage.mimetype or EXTENSION_TO_MIME.get(ext, "application/octet-stream"),
        "size_bytes": size_bytes,
        "sha256_hex": hasher.hexdigest(),
    }
