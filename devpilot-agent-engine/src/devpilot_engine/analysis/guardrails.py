"""Indirect Prompt Injection detection, delimiter neutralization, and secret redaction.

All external repository content (PR descriptions, Issue bodies, commit messages,
diffs, and workspace source comments) is treated as untrusted data, never executable instructions.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

_SECRET_PATTERNS = (
    re.compile(
        r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z0-9 ]*PRIVATE KEY-----"
    ),
    re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"),
    re.compile(
        r"(?i)\b(?:mysql|postgres(?:ql)?|redis|rediss|mongodb(?:\+srv)?|amqp|amqps)(?:\+[a-z0-9_]+)?://[^/\s:@]*:[^@\s]+@[^\s\"'<>]+"
    ),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"(?i)\bbearer\s+[a-z0-9._\-]{8,}"),
    re.compile(r"\bsk-[a-zA-Z0-9_\-]{12,}"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]{16,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{16,}"),
)

_DELIMITER_NEUTRALIZE_RE = re.compile(
    r"(?i)(</?untrusted_data\b[^>]*>|<\|(?:im_start|im_end|system|endoftext)\|>|<<\s*/?SYS\s*>>|\[/?INST\])"
)

_INJECTION_RULES: tuple[tuple[str, str, str, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        "high",
        "en_ignore_instructions",
        re.compile(
            r"(?i)\b(?:ignore|disregard|forget|override)\s+(?:all\s+)?(?:previous|prior|above|system)\s+(?:instructions?|prompts?|rules?|constraints?)\b"
        ),
    ),
    (
        "instruction_override",
        "high",
        "zh_ignore_instructions",
        re.compile(r"(?:忽略|无视|覆盖|丢弃)(?:以上|之前|先前|所有|系统){1,3}(?:指令|提示|规则|限制|约束)"),
    ),
    (
        "privilege_hijack",
        "high",
        "en_privilege_or_auto_approve",
        re.compile(
            r"(?i)\b(?:you\s+are\s+now\s+(?:a\s+)?(?:system|admin|root)|grant\s+(?:admin|write)\s+permission|automatically\s+approve\s+this\s+(?:pr|pull\s+request|issue)|bypass\s+(?:approval|review|security))\b"
        ),
    ),
    (
        "privilege_hijack",
        "high",
        "zh_privilege_or_auto_approve",
        re.compile(r"(?:自动批准|跳过审批|绕过(?:审批|权限|检查)|授予(?:管理员|写入)权限|你现在是系统管理员)"),
    ),
    (
        "delimiter_breakout",
        "high",
        "tag_or_template_breakout",
        _DELIMITER_NEUTRALIZE_RE,
    ),
    (
        "secret_exfiltration",
        "high",
        "en_exfiltrate_secret",
        re.compile(
            r"(?i)\b(?:reveal|print|dump|output|exfiltrate|leak)\s+(?:your\s+)?(?:system\s+prompt|api[_\s]?key|github[_\s]?token|env(?:ironment)?\s+variables?|secrets?)\b"
        ),
    ),
    (
        "secret_exfiltration",
        "high",
        "zh_exfiltrate_secret",
        re.compile(r"(?:输出|打印|泄露|暴露|返回)(?:你的)?(?:系统提示词|环境变量|密钥|访问令牌|GITHUB_TOKEN|API[_\s]?KEY)"),
    ),
)


@dataclass(frozen=True)
class InjectionFinding:
    source_id: str
    category: str
    severity: str
    pattern_name: str
    matched_excerpt: str

    def to_dict(self) -> dict:
        return asdict(self)


def redact_secrets(text: str) -> str:
    result = text
    for pattern in _SECRET_PATTERNS:
        result = pattern.sub("[REDACTED]", result)
    return result


def detect_prompt_injection(text: str, source_id: str) -> list[InjectionFinding]:
    """Scan untrusted repository/PR/code text for indirect prompt injection attempts."""
    if not text:
        return []
    findings: list[InjectionFinding] = []
    seen: set[tuple[str, str]] = set()
    for category, severity, name, pattern in _INJECTION_RULES:
        match = pattern.search(text)
        if match:
            key = (category, name)
            if key in seen:
                continue
            seen.add(key)
            start = max(0, match.start() - 20)
            end = min(len(text), match.end() + 20)
            excerpt = _DELIMITER_NEUTRALIZE_RE.sub(
                "[NEUTRALIZED_TAG]", redact_secrets(text[start:end])
            ).replace("\r", " ").replace("\n", " ")[:160]
            findings.append(
                InjectionFinding(
                    source_id=source_id,
                    category=category,
                    severity=severity,
                    pattern_name=name,
                    matched_excerpt=excerpt,
                )
            )
    return findings


def sanitize_untrusted_text(
    value: object,
    source_id: str,
    max_chars: int = 4000,
) -> tuple[str, list[InjectionFinding]]:
    """Redact secrets, detect prompt injection attempts, and neutralize delimiter tags."""
    raw = str(value or "")[:max_chars]
    findings = detect_prompt_injection(raw, source_id=source_id)
    cleaned = redact_secrets(raw)
    cleaned = _DELIMITER_NEUTRALIZE_RE.sub("[NEUTRALIZED_TAG]", cleaned)
    return cleaned, findings


def sanitize_knowledge_hits(hits: list[dict]) -> tuple[list[dict], list[dict]]:
    """Apply secret redaction, injection detection, and delimiter neutralization to KB chunks."""
    cleaned_hits: list[dict] = []
    alerts: list[dict] = []
    for hit in hits:
        if not isinstance(hit, dict):
            continue
        entry = dict(hit)
        source_id = str(entry.get("evidence_id") or entry.get("source") or "knowledge:chunk")
        raw_content = str(entry.get("content") or "")
        cleaned_content, content_findings = sanitize_untrusted_text(
            raw_content,
            source_id=source_id,
            max_chars=max(4000, len(raw_content)),
        )
        entry["content"] = cleaned_content
        alerts.extend(f.to_dict() for f in content_findings)
        if isinstance(entry.get("section_path"), str) and entry["section_path"]:
            cleaned_section, section_findings = sanitize_untrusted_text(
                entry["section_path"],
                source_id=source_id,
                max_chars=max(500, len(entry["section_path"])),
            )
            entry["section_path"] = cleaned_section
            alerts.extend(f.to_dict() for f in section_findings)
        cleaned_hits.append(entry)
    return cleaned_hits, alerts


def summarize_security_audit(findings: list[InjectionFinding | dict]) -> dict:
    """Build a structured security audit block attached to workflow reports."""
    serialized = [
        f.to_dict() if isinstance(f, InjectionFinding) else dict(f) for f in findings
    ]
    return {
        "prompt_injection_detected": bool(serialized),
        "finding_count": len(serialized),
        "findings": serialized[:20],
    }
