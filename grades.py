import hashlib
import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path
from urllib.parse import urljoin, urlsplit
import requests
from bs4 import BeautifulSoup

BASE = "https://candidature.hestim.ma"
PATH = "/portal_com/my/notes"


def page():
    with requests.Session() as session:
        login = session.get(BASE + PATH, timeout=40)
        login.raise_for_status()
        form = BeautifulSoup(login.text, "html.parser").select_one("form.oe_login_form")
        data = {field["name"]: field.get("value", "") for field in form.select("input[name]")}
        data.update(login=os.environ["HESTIM_USERNAME"], password=os.environ["HESTIM_PASSWORD"])
        reply = session.post(BASE + "/web/login", data=data, allow_redirects=False, timeout=40)
        reply.raise_for_status()
        notes = session.get(BASE + PATH, timeout=40)
        notes.raise_for_status()
        if urlsplit(notes.url).path.rstrip("/") != PATH:
            raise RuntimeError("Sign-in did not reach the grades page")
        seen = set()
        while True:
            if notes.url in seen:
                raise RuntimeError("Repeated grade page")
            seen.add(notes.url)
            doc = BeautifulSoup(notes.text, "html.parser")
            yield doc
            link = doc.select_one(".pagination a[rel~=next], .pagination .page-item:last-child:not(.disabled) a")
            if not link:
                return
            url = urljoin(notes.url, link.get("href", ""))
            if url in seen or url == notes.url:
                return
            parsed = urlsplit(url)
            if parsed.netloc != urlsplit(BASE).netloc or parsed.scheme != "https" or not parsed.path.startswith(PATH):
                raise RuntimeError("Unexpected grade pagination link")
            notes = session.get(url, timeout=40)
            notes.raise_for_status()


def grades():
    results = []
    for doc in page():
        for table in doc.select("table"):
            headers = [c.get_text(" ", strip=True) for c in table.select("thead th")]
            if headers != ["Date d'examen", "Module", "Matière", "Type d'examen", "Note"]:
                continue
            for row in table.select("tbody tr"):
                cells = [c.get_text(" ", strip=True) for c in row.select("td")]
                if len(cells) == 1 and row.select_one("td[colspan]"):
                    continue
                if len(cells) != 5:
                    raise RuntimeError("Unexpected grade row layout")
                date, module, subject, exam, mark = cells
                match = re.fullmatch(r"(\d+(?:[.,]\d+)?)\s*(?:/\s*20)?", mark)
                if match:
                    key = hashlib.sha256(json.dumps(cells[:4]).encode()).hexdigest()
                    results.append((key, f"🎓 New grade added\n{subject or module} — {exam}\nGrade: {match[1]}/20"))
                elif re.search(r"\d", mark):
                    raise RuntimeError("Unrecognized numeric grade format")
            break
        else:
            raise RuntimeError("Grade table missing or changed")
    return results


def save(path, state):
    path.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    subprocess.run(["git", "add", str(path)], check=True)
    subprocess.run(["git", "commit", "-m", "Update grade notification history"], check=True)
    subprocess.run(["git", "push"], check=True)


def main():
    rows = grades()
    path = Path("grade-history.json")
    if not path.exists():
        save(path, Counter(key for key, _ in rows))
        print(f"Baseline saved with {len(rows)} numeric grades")
        return
    previous = json.loads(path.read_text())
    counts = Counter()
    for key, message in rows:
        counts[key] += 1
        if counts[key] <= previous.get(key, 0):
            continue
        try:
            response = requests.post(
                f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}/sendMessage",
                data={"chat_id": os.environ["TELEGRAM_CHAT_ID"], "text": message},
                timeout=30,
            )
        except requests.RequestException:
            raise RuntimeError("Telegram connection failed") from None
        if not response.ok or not response.json().get("ok"):
            raise RuntimeError("Telegram did not accept the notification")
        previous[key] = counts[key]
        save(path, previous)


if __name__ == "__main__":
    main()
