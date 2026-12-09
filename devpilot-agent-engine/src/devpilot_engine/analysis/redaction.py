import re


def redact(value, secrets=()):
    if isinstance(value, dict):
        return {
            str(k): "[REDACTED]"
            if re.fullmatch(
                r"(?i)(?:api[_ -]?key|authorization|password|token|access_token|密码|密钥)", str(k)
            )
            else redact(v, secrets)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item, secrets) for item in value]
    if not isinstance(value, str):
        return value
    for secret in secrets:
        if secret:
            value = value.replace(secret, "[REDACTED]")
    value = re.sub(
        r"""(?i)((?:api[_ -]?key|authorization|password|token|密码|密钥)["']?\s*(?:[:=：]|是|为)\s*)(?:["'][^"']*["']|Bearer\s+[^\s,;]+|[^\s,;}\]]+)""",
        r"\1[REDACTED]",
        value,
    )
    return re.sub(r"(?i)\bbearer\s+[a-z0-9._-]+|\bsk-[a-z0-9_-]{12,}", "[REDACTED]", value)
