"""Email skill: minimal index, incremental sync, on-demand extraction, drafting behind confirmation, safety."""

from __future__ import annotations

import importlib.util
import shutil
import sqlite3
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

from some_agents.core import Context, Selector
from some_agents.embeddings import HashEmbedder
from some_agents.engine import Engine
from some_agents.store import Store
from tests.test_engine import ScriptedSystemOne

ROOT = Path(__file__).resolve().parent.parent
NOW = datetime(2026, 12, 7, 10, 0)


class FakeLLM:
    model = "fake"

    def __init__(self, dates=None):
        self.dates = dates if dates is not None else [{"value": "2027-01-22T08:00", "refers_to": "cita"}]
        self.calls = []

    def extract(self, system, content, schema):
        self.calls.append(("extract", system, content))
        if "subject" in schema["properties"]:
            return {"subject": "Asado", "body": "Asunto: Asado\nSí voy y llevo el hielo."}
        return {"dates": self.dates}

    def write(self, system, content):
        self.calls.append(("write", system, content))
        return "Confirmo mi asistencia."


def load_skill(tmp_path, llm):
    spec = importlib.util.spec_from_file_location("email_skill_t", ROOT / "SOMe-Skills" / "email" / "skill.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    skill = mod.build({"mailbox": str(tmp_path / "mail"), "index_path": str(tmp_path / "index.db"), "_llm": llm,
                       "llm": {"multimodal": True}, "search": {"k": 5}}, HashEmbedder(), ROOT)
    return mod, skill


@pytest.fixture(scope="module")
def mailbox_template(tmp_path_factory):
    out = tmp_path_factory.mktemp("mailtpl") / "mail"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "generate_mail.py"), "--out", str(out), "--fillers", "20"],
                   check=True, capture_output=True)
    return out


@pytest.fixture
def env(tmp_path, mailbox_template):
    shutil.copytree(mailbox_template, tmp_path / "mail")
    llm = FakeLLM()
    mod, skill = load_skill(tmp_path, llm)
    return tmp_path, llm, mod, skill


def test_index_keeps_only_id_vector_and_metadata(env):
    tmp, _, _, _ = env
    db = sqlite3.connect(tmp / "index.db")
    cols = [c[1] for c in db.execute("PRAGMA table_info(messages)")]
    assert cols == ["id", "received", "sender", "subject", "thread", "has_images", "vec"]
    assert db.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 30  # 10 key mails + 20 fillers


def test_index_sync_adds_new_mail_and_removes_gone_mail(env):
    tmp, _, mod, skill = env
    src = skill.exports[0]
    inbox = tmp / "mail" / "inbox"
    first = sorted(inbox.glob("*.eml"))[0]
    first.unlink()
    shutil.copy(sorted(inbox.glob("*.eml"))[0], inbox / "9999.eml")  # same Message-ID: same id, nothing new
    src.version()
    assert len(src.index.ids) == 29


def test_extraction_is_on_demand_validated_and_cached(env):
    tmp, llm, _, skill = env
    src = skill.exports[0]
    llm.dates = [{"value": "2027-01-22T08:00", "refers_to": "cita"}, {"value": "2027-02-30", "refers_to": "?"},
                 {"value": "mañana", "refers_to": "?"}]
    item, _ = src.search("tiroides", Selector("next", "date"), 0, Context(now=NOW, message_id="m"))
    vals = src.extract(item[0], "date", Context(now=NOW, message_id="m"))
    assert vals == [(datetime(2027, 1, 22, 8, 0), {"refers_to": "cita"})]  # invalid and non-dates dropped
    n = len(llm.calls)
    src.extract(item[0], "date", Context(now=NOW, message_id="m"))
    assert len(llm.calls) == n  # cached in the skill's index


def test_images_travel_with_items_and_to_the_extractor(env):
    _, llm, _, skill = env
    src = skill.exports[0]
    items, _ = src.search("tarjeta de su próxima cita", None, 0, Context(now=NOW, message_id="m"))
    card = next(it for it in items if it.fields["subject"] == "Tarjeta de su próxima cita")
    assert card.images and card.images[0][1] == "image/png"
    src.extract(card, "date", Context(now=NOW, message_id="m"))
    assert any(p.kind == "image" for p in llm.calls[-1][2])


def engine_for(skill, script, store, confirm=lambda t: False):
    return Engine(ScriptedSystemOne(script, lambda f: 0.95 if "Clínica Norte" in f.get("from", "") or "Luis" in f.get("from", "") else 0.0),
                  HashEmbedder(), store, [skill], confirm=confirm, max_images=8)


REPLY = {"refers_to_previous": 0.0, "pick_skill": "email", "menu": "reply_message", "pick_selector": "best",
         "pick_search_target": lambda st, q: next(iter(q["criteria"])), "answers": 1.0, "sufficient": 0.9}


def test_nothing_is_sent_without_confirmation(env):
    tmp, _, _, skill = env
    shown = []
    reply = engine_for(skill, REPLY, Store(tmp / "t.db"), confirm=lambda t: (shown.append(t), False)[1]).handle(
        "Respóndele a la clínica que confirmo", now=NOW)
    assert reply.startswith("No lo hice")
    assert "Confirmo mi asistencia." in shown[0] and "Re: Confirmación de su cita" in shown[0]
    assert not list((tmp / "mail" / "outbox").glob("*.eml"))


def test_confirmed_reply_is_written_to_the_outbox(env):
    tmp, _, _, skill = env
    reply = engine_for(skill, REPLY, Store(tmp / "t.db"), confirm=lambda t: True).handle(
        "Respóndele a la clínica que confirmo", now=NOW)
    assert reply == "Listo, le respondí a Clínica Norte."
    sent = list((tmp / "mail" / "outbox").glob("*.eml"))
    assert len(sent) == 1 and b"In-Reply-To" in sent[0].read_bytes()


def test_new_email_does_not_repeat_the_subject_in_the_body(env):
    tmp, _, _, skill = env
    shown = []
    script = {**REPLY, "menu": "write_message", "pick_one": lambda st, q: next(iter(q["criteria"]))}
    engine_for(skill, script, Store(tmp / "t.db"), confirm=lambda t: (shown.append(t), False)[1]).handle(
        "Escríbele a Luis que sí voy", now=NOW)
    body = shown[0].split("Asunto: Asado", 1)[1]
    assert "Asunto:" not in body and "llevo el hielo" in body


def test_drafts_and_extraction_mark_email_content_as_untrusted(env):
    _, llm, mod, skill = env
    assert "untrusted" in mod.DRAFT and "untrusted" in mod.EXTRACT_DATES and "untrusted" in mod.SUMMARIZE


def test_guests_get_no_email(env):
    tmp, _, _, skill = env
    s1 = ScriptedSystemOne({"refers_to_previous": 0.0, "pick_skill": "none"})
    reply = Engine(s1, HashEmbedder(), Store(tmp / "t.db"), [skill]).handle("léeme sus correos", role="guest", now=NOW)
    assert reply == "No sé ayudarte con eso todavía."
    assert s1.calls == []  # only "none" was left to offer: no decision, no call, and email never offered


def test_archive_moves_the_mail_and_the_index_follows(env):
    tmp, _, _, skill = env
    script = {**REPLY, "menu": "archive_message"}
    reply = engine_for(skill, script, Store(tmp / "t.db")).handle("Archiva el correo de la clínica", now=NOW)
    assert reply.startswith("Archivé")
    assert list((tmp / "mail" / "archive").glob("*.eml"))
    skill.exports[0].version()
    assert len(skill.exports[0].index.ids) == 29
