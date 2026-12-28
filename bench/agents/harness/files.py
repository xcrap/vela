"""Source files as plain data: collect, compare, clean and write them."""
import hashlib
import os

# Lock files are left out in every language. Cargo writes one by itself, which
# would make untouched files look like a new version.
SOURCES = {"vela": (".vel",), "rust": (".rs", ".toml"), "blood": (".blood",)}
IGNORED_DIRS = {"target", ".blood", ".git", "node_modules"}
MASK = "[secret]"


def sources(project, lang):
    """The submitted source files. Links and build products are left out."""
    found = {}
    for folder, dirs, names in os.walk(project):
        dirs[:] = sorted(d for d in dirs if d not in IGNORED_DIRS)
        for name in sorted(names):
            path = os.path.join(folder, name)
            if not name.endswith(SOURCES[lang]) or not os.path.isfile(path):
                continue
            try:
                with open(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
                    if os.fstat(f.fileno()).st_size <= 1 << 20:
                        found[os.path.relpath(path, project)] = f.read()
            except OSError:
                pass  # A link, or a file that the agent removed just now.
    return found


def digest(files):
    h = hashlib.sha256()
    for name in sorted(files):
        for part in (name.encode(errors="surrogateescape"), files[name]):
            h.update(len(part).to_bytes(8, "little"))
            h.update(part)
    return h.hexdigest()


def write_tree(root, files):
    for name, data in files.items():
        path = os.path.join(str(root), name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)


def redact(value, secrets):
    """Remove secrets from text, bytes and everything inside lists and dictionaries."""
    if isinstance(value, dict):
        return {redact(k, secrets): redact(v, secrets) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v, secrets) for v in value]
    for secret in secrets if isinstance(value, (str, bytes)) else ():
        value = value.replace(secret, MASK) if isinstance(value, str) else value.replace(secret.encode(), MASK.encode())
    return value
