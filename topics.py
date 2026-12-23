"""Local, extractive topic notes. Only quoted evidence is promoted for review."""

import re
from datetime import datetime, timedelta, timezone

MOSCOW = timezone(timedelta(hours=3))
TOPICS = [
    ("PostgreSQL", r"\bpostgres(?:ql)?\b"),
    ("История чатов", r"истори\w* (?:чат|диалог)"),
    ("Automated testing", r"\b(?:unit tests?|integration tests?)\b"),
]
CONTROL = re.compile(
    r"^(?:статус|проверка связи|тест|status|ping|thanks|что такое \S+)[?.! ]*$",
    re.IGNORECASE,
)
SHORT = re.compile(
    r"^(да|нет|ок|хорошо|делай|разрешаю|согласен|продолжай|стоп|почини|спасибо|давай)[.! ]*$",
    re.IGNORECASE,
)
SIGNAL = re.compile(
    r"why |how |compare|debug|design|decide|failure|error|почему|сравн|выбор|причин|разбер|проблем|ошиб|не работа|настро|исслед|анализ|решени|доработ|как |придум|архитект|стоит ли|реализ|разработ|надеж|надёж|предлага|предпочита",
    re.IGNORECASE,
)
RULES = {
    "context/Logs/Bugs and Gotchas": r"error|failed|ошибк|сбой|не удалось|не работает|исправил|пропуск звука",
    "context/Logs/Decision Log": r"we decided|agreed|решили|согласов|выбираю|утвержд|договорил|принято решение",
    "context/Memory/Preferences": r"i prefer|хотелось бы|предпочитаю|всегда |по умолчанию|не сохраняй|не добавляй",
}


def plain(text):
    text = re.sub(
        r"https?://\S+|\[\[.*?\]\]|[a-z]:[\\/]\S+", "", text, flags=re.IGNORECASE
    )
    return " ".join(re.sub(r"[^\w .,!?\-а-яА-ЯёЁ]", " ", text).split())


def snippet(text, limit=210):
    text = plain(text)
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def group(rows):
    groups = {}
    current = None
    for stamp, role, text in rows:
        if role == "assistant":
            if current is not None:
                current.append((stamp, role, text))
            continue
        if SHORT.fullmatch(text):
            if current:
                current.append((stamp, role, text))
            continue
        if CONTROL.search(text) or re.search(
            r"(?i)(?:[/\\]private[/\\]|не сохраняй (?:эту переписку|этот чат))", text
        ):
            current = None
            continue
        title = next(
            (
                name
                for name, pattern in TOPICS
                if re.search(pattern, text, re.IGNORECASE)
            ),
            None,
        )
        if (
            title
            or not current
            or (
                len(text) > 100
                and SIGNAL.search(text)
                and not re.match(r"(?i)^(а |ещ[её]|тогда|если|но |плюс|у нас)", text)
            )
        ):
            title = title or snippet(text, 60).strip(". ")
            if not title:
                current = None
                continue
            current = groups.setdefault(title, [])
        current.append((stamp, role, text))
    for title, turns in groups.items():
        questions = [t for _, r, t in turns if r == "user" and not SHORT.fullmatch(t)]
        answers = [t for _, r, t in turns if r == "assistant"]
        if not answers or not questions:
            continue
        if not (any(title == n for n, _ in TOPICS) or SIGNAL.search(questions[0])):
            continue
        yield title, turns


def evidence(turns, root):
    seen = set()
    for path, pattern in RULES.items():
        file = root / (path + ".md")
        if not file.exists():
            continue
        existing = plain(file.read_text(encoding="utf-8")).casefold()
        for stamp, role, text in reversed(turns):
            if path.endswith("Preferences") and role != "user":
                continue
            line = next(
                (
                    candidate
                    for candidate in text.splitlines()
                    if re.search(pattern, candidate, re.IGNORECASE)
                    and len(candidate) > 14
                ),
                None,
            )
            if not line:
                continue
            quote = snippet(line)
            if not quote or quote in seen or quote.casefold() in existing:
                continue
            seen.add(quote)
            author = "пользователь" if role == "user" else "ассистент"
            yield f"- [[{path}]] · {author}, {stamp} — {quote}"
            break


def notes(thread, rows, root):
    for title, turns in group(rows):
        start = datetime.fromisoformat(turns[0][0]).astimezone(MOSCOW)
        day = start.date().isoformat()
        safe = re.sub(r'[<>:"/\\|?*]', "", title[:65]).strip(". ")
        filename = f"{day} {safe} {thread[:8]}.md"
        path = root / "history" / "topics" / day[:4] / day[5:7] / filename
        parts = [
            "---",
            f"date: {day}",
            f"thread_id: {thread}",
            "status: proposed",
            "tags: [chat-history]",
            "---",
            f"# {title}",
        ]
        questions = [
            snippet(t) for _, r, t in turns if r == "user" and not SHORT.fullmatch(t)
        ]
        answers = [snippet(t, 350) for _, r, t in turns if r == "assistant"]
        parts += [
            "## Запрос",
            questions[0],
            "## Последний ответ · фрагмент",
            answers[-1],
        ]
        links = list(evidence(turns, root))
        if links:
            parts += ["## Для сверки с памятью", "\n".join(links)]
        parts.append("## Диалог · UTC")
        for stamp, role, text in turns:
            author = "Пользователь" if role == "user" else "Ассистент"
            # Quotes keep pasted headings out of the note outline. Disable embeds.
            text = text.replace("![[", "[[").replace("![", "[")
            parts.append(f"**{author}** · {stamp}\n\n> " + text.replace("\n", "\n> "))
        yield path, ("\n\n".join(["\n".join(parts[:6]), *parts[6:]]) + "\n").encode()
