"""Stored knowledge size is separate from tool/model evidence size."""

MAX_DOCUMENT_BYTES = 3 * 1024 * 1024
# JSON may escape one input byte as six ASCII bytes; allow catalog/scope metadata.
MAX_UPLOAD_REQUEST_BYTES = 6 * MAX_DOCUMENT_BYTES + 128 * 1024
MAX_EVIDENCE_CHARS = 4000
