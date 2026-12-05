import os
from urllib.parse import urlsplit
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
        return BeautifulSoup(notes.text, "html.parser")


if __name__ == "__main__":
    doc = page()
    for table in doc.select("table"):
        print("Columns", [c.get_text(" ", strip=True) for c in table.select("thead th")])
    print("Tables", len(doc.select("table")))
