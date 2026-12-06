from . import pages as p
from .contributions import ACTIONS, STATES, review_checks
from .data import has_door_content
from .mail import LABELS


def overview(workflow, req, rows, days, config):
    pending = sum(row["status"] in {"submitted", "application"} for row in rows)
    released = sum(row["status"] == "approved" for row in rows)
    data = []
    for row in rows:
        draft = workflow.draft(row)
        status = STATES[row["status"]]
        if row["permission_pending"]:
            status += " · Rechtebestätigung offen"
        missing = []
        if not has_door_content(draft):
            missing.append("Beitragsinhalt")
        if draft.get("image") and not draft.get("alt"):
            missing.append("Bildbeschreibung")
        if missing:
            status += " · Fehlt: " + ", ".join(missing)
        day = f'{row["day"]}. Dezember' if row["day"] else "Teilnahme"
        data.append(f'<li><a href="/beitrag/{row["id"]}"><span>{day} · {p.h(draft["title"] or "Entwurf")}<br>'
                    f'<small>{p.h(draft["author"] or row["email"])}</small></span><small>{p.h(status)}</small></a></li>')
    heading = ('<section class="heading"><h1>Beiträge mit persönlichem Zugang</h1>'
               f'<p>{len(rows)} Beiträge · {pending} zur Prüfung · {released} freigegeben · {len(days)} freie Tage</p></section>')
    if req.option("info") == "deleted":
        heading += p.notice("Das Türchen mit seinen privaten Dateien wurde gelöscht.")
    items = '<ul class="rows">' + ''.join(data) + '</ul>' if data else '<p>Hier erscheinen Beiträge von angemeldeten Teilnehmenden.</p>'
    fields = workflow.day_select(days, "Öffnungstag") + p.field("Öffentlicher Name (optional)", "name", maximum=100)
    fields += p.field("E-Mail-Adresse für Zugang und Rückfragen", "email", kind="email", maximum=254, required=True)
    fields += p.check("Bearbeitungszugang für diese Adresse erlauben", "grant")
    creation = ('<h2>Redaktionelles Türchen anlegen</h2>' + p.form(req.path, req.csrf, fields, p.button("Türchen anlegen"))) if days else ''
    return heading + items + creation


def files_info(identifier, draft, *, review=False, history=None):
    query = f"?fassung={history}" if history else "?stand=pruefung" if review else "?stand=entwurf"
    image = (f'<img class="editor-image" src="/beitrag/{identifier}/bild{query}" alt="{p.h(draft.get("alt"))}">'
             if draft.get("image") else "")
    document = (f'<p><a href="/beitrag/{identifier}/datei{query}">Datei öffnen</a> · '
                f'<a href="/beitrag/{identifier}/datei{query}&amp;download=1">Datei herunterladen</a></p>'
                if draft.get("download") else "")
    if not document and draft.get("link"):
        document = f'<p><a href="{p.h(draft["link"])}" rel="noreferrer">{p.h(p.attachment_label(draft))}</a></p>'
    return image + document


def edit_fields(workflow, row, draft, config):
    identifier = row["id"]
    main = ('<fieldset><legend>Türchenkarte</legend>'
            '<p class="hint">Gib deinem Beitrag einen Titel. Du kannst einen Text, ein Bild, eine Datei oder einen Link teilen und die Inhalte kombinieren.</p>'
            + '<div id="karte-titel">' + p.field("Titel", "title", draft.get("title"), maximum=110) + '</div>'
            + '<div id="karte-text">' + p.field("Beschreibung", "text", draft.get("text"), "textarea", 5000) + '</div>'
            + '<div id="karte-name">' + p.field("Öffentlicher Name (optional)", "author", draft.get("author"), maximum=100)
            + p.field("Website oder Profil (optional)", "website", draft.get("website"), "url", 1000) + '</div>'
            + files_info(identifier, draft)
            + '<div id="karte-bild">' + p.upload("Türchenbild (optional, PNG/JPG/WebP bis 8 MB)", "image")
            + p.check("Vorhandenes Bild entfernen", "remove_image")
            + p.field("Alternativtext zum Bild", "alt", draft.get("alt"), maximum=180) + '</div>'
            + '<div id="karte-datei">' + p.field("HTTPS-Link (optional, alternativ zur Datei)", "link", draft.get("link"), "url", 1000)
            + p.field("Beschriftung für Link oder Download (optional)", "link_label", p.attachment_label(draft, use_default=False), maximum=80)
            + p.upload("Datei zum Beitrag (optional, PDF/JPG/PNG bis 25 MB)", "download", "application/pdf,image/jpeg,image/png")
            + p.check("Vorhandene Datei entfernen", "remove_download") + '</div></fieldset>')
    info = ('<fieldset><legend>Für Redaktion und Freigabe</legend>'
            + p.field("Private E-Mail für Rückfragen", "contact", draft.get("contact"), "email", 254)
            + p.field("Ergänzende Hinweise für die Redaktion (optional)", "offer", draft.get("offer"), "textarea", 1000)
            + p.check("Ich brauche Hilfe beim Bild", "image_help", draft.get("image_help"))
            + p.check("Ich brauche Hilfe bei der Beschreibung", "text_help", draft.get("text_help"))
            + '<details><summary>Angaben für die Beschreibungshilfe</summary><div class="fields">'
            + p.field("Für wen ist der Beitrag gedacht?", "target", draft.get("target"), maximum=300)
            + p.field("Was hilft es zu tun?", "benefit", draft.get("benefit"), maximum=400)
            + p.field("Was ist konkret enthalten?", "facts", draft.get("facts"), "textarea", 1000)
            + p.field("Format", "format", draft.get("format"), maximum=80)
            + p.field("Bedingungen für den Zugang", "conditions", draft.get("conditions"), maximum=500)
            + '</div></details><p><a href="/mitmachen/regeln">Mitmachregeln lesen</a></p>'
            + p.check("Ich bestätige die aktuellen Mitmachregeln", "accept_rules", draft.get("rules") == workflow.rule_version(config))
            + p.check("Ich darf den Beitrag teilen und stimme der Veröffentlichung zu", "rights", draft.get("rights")) + '</fieldset>')
    return main + info


def card(identifier, day, draft, *, reviewer=False, editable=False, history=None):
    section = 'Eingereichte Prüffassung' if reviewer else 'Gespeicherte Türchenkarte'
    controls = (("bild", "Bild"), ("titel", "Titel"), ("text", "Beschreibung"), ("datei", "Datei oder Link"), ("name", "Name und Website"))
    links = ''.join(f'<a href="#karte-{name}">{label} bearbeiten</a>' for name, label in controls)
    change = '<details class="card-edits"><summary>Bearbeitungsfelder zeigen</summary><div class="actions">' + links + '</div></details>' if editable else ''
    author = p.h(draft.get("author") or "")
    if draft.get("website") and author:
        author = f'<a href="{p.h(draft["website"])}" rel="noreferrer">{author}</a>'
    return (f'<section class="card article contribution-card"><p class="season">{section}</p>'
            f'<h2>{p.h(draft.get("title") or (f"Türchen {day}" if day else "Mein Vorschlag"))}</h2>'
            + files_info(identifier, draft, review=reviewer, history=history)
            + f'<p class="content-text">{p.h(draft.get("text", ""))}</p><p>{author}</p>{change}</section>')


def editor(workflow, req, config, row, editable, days, occupied, history, mail_jobs):
    draft, frozen = workflow.draft(row), workflow.reviewed(row)
    identifier = row["id"]
    path = f'/beitrag/{identifier}'
    status = STATES[row["status"]]
    day = row["day"]
    step = f'Türchen {day} bearbeiten' if day else 'Teilnahme vorbereiten'
    body = (f'<section class="heading"><h1>{step}</h1><p>{p.h(status)}</p>'
            + (f'<p class="notice content-text">{p.h(row["feedback"])}</p>' if row["feedback"] else ''))
    if row["permission_pending"]:
        body += '<p class="notice">Die Bestätigung der Nutzungsrechte im Kalender steht noch aus.</p>'
    body += '<p><a href="/pflege/beitraege">Zur Beitragsübersicht</a></p>' if req.admin else '<p><a href="/konto">Mein Konto</a> · <a href="/">Zum Kalender</a></p>'
    body += '</section>'
    if req.option("info") in {"saved", "submitted"}:
        body += p.notice("Als feste Prüffassung eingereicht." if req.option("info") == "submitted" else "Gespeichert.")
    if req.admin:
        body += f'<p>Rückmeldung · {p.h(LABELS.get(row["mail"], row["mail"]))}</p>'
    if frozen:
        body += card(identifier, day, frozen, reviewer=True)
    body += card(identifier, day, draft, editable=editable)
    revision = p.hidden("revision", row["revision"])
    if editable:
        buttons = p.button("Entwurf speichern", "save") + p.button("Feste Prüffassung einreichen", "submit", True)
        fields = revision + edit_fields(workflow, row, draft, config)
        if req.admin and day:
            fields += ('<details><summary>Beim Speichern auch den Öffnungstag ändern</summary>'
                       '<p>Wähle die Daten hier und klicke anschließend Entwurf speichern.</p>'
                       + move_fields(workflow, days, occupied) + '</details>')
        body += '<div id="kartendaten">' + p.form(path, req.csrf, fields, buttons, True) + '</div>'
        if frozen and not req.admin:
            body += p.form(path, req.csrf, revision, p.button("Prüffassung zurückziehen", "recall", True))
    else:
        body += '<p>Mit der Öffnung übernimmt die Redaktion die weitere Pflege.</p>'
    if history:
        entries = ''.join(f'<li><a href="{path}/fassung?id={past["id"]}">{p.h(past["kind"])} · {p.h(past["created"][:10])}</a></li>' for past in history)
        body += '<h2>Fassungsverlauf</h2><ul>' + entries + '</ul>'
    if not req.admin:
        if not day and config["participation"] in {"direct", "both"}:
            with workflow.store.connect() as db:
                free = workflow.available(db, config, member=True)
            if free:
                body += p.form(path, req.csrf, revision + workflow.day_select(free, "Freier Öffnungstag"), p.button("Vorhandenen Entwurf übernehmen", "adopt"))
        return body
    if mail_jobs:
        jobs = ''.join(f'<li>{p.h(entry["subject"])} · {p.h(LABELS.get(entry["status"], entry["status"]))}</li>' for entry in mail_jobs)
        body += '<h2>Rückmeldungen</h2><ul>' + jobs + '</ul>'
    body += admin_sections(workflow, req, row, days, occupied, revision, path, frozen or draft, config)
    return body


def admin_sections(workflow, req, row, days, occupied, revision, path, examined, config):
    day = row["day"]
    title = '<h2>Prüfung und Rückmeldung</h2>'
    private = f'<p>Privater Kontakt · {p.h(examined.get("contact") or row["email"])}</p>'
    if examined.get("offer"):
        private += f'<p>Ergänzende Hinweise · {p.h(examined["offer"])}</p>'
    if examined.get("conditions"):
        private += f'<p>Zugangsbedingungen · {p.h(examined["conditions"])}</p>'
    decisions = dict(ACTIONS)
    if not day:
        decisions.pop("date")
        decisions["approve"] = "Teilnahme zusagen und Tag zuweisen"
    options = ''.join(f'<option value="{key}">{p.h(label)}</option>' for key, label in decisions.items())
    fields = (revision + '<label>Entscheidung<select name="decision">' + options + '</select></label>'
              + p.field("Persönliche Nachricht oder Korrekturhinweis", "feedback", kind="textarea", maximum=2000)
              + ''.join(p.check(label, key) for key, label in review_checks(examined)))
    if not day:
        with workflow.store.connect() as db:
            upcoming = workflow.available(db, config, member=True)
        fields += workflow.day_select(upcoming, "Zuweisung bei Zusage")
    if row["editorial"]:
        fields += p.check("Erlaubnis liegt bereits vor. Erste Freigabe ohne Mail, Bestätigung im Kalender offen lassen.", "waive")
    body = title + private + p.form(path, req.csrf, fields, p.button("Rückmeldung prüfen", "review_preview"))
    if day:
        fields = revision + move_fields(workflow, days, occupied)
        body += '<h2>Öffnungstag ändern</h2>' + p.form(path, req.csrf, fields, p.button("Tag ändern oder tauschen", "move"))
        body += p.form(path, req.csrf, revision, p.button("Öffentliche Freigabe zurückziehen", "unpublish", True))
    if row["editorial"] and not row["link_access"]:
        body += p.form(path, req.csrf, revision, p.button("Bearbeitungszugang erlauben", "grant", True))
    body += p.form(path, req.csrf, revision, p.button("Beschreibungshilfe öffnen", "suggest", True))
    body += ('<h2>Beitrag und Dateien löschen</h2>' + p.form(path, req.csrf, revision
             + p.check(f'„{workflow.draft(row).get("title") or "Entwurf"}“ dauerhaft löschen und Tag freigeben', "confirm_delete"),
             p.button("Dauerhaft löschen", "delete", True)))
    return body


def move_fields(workflow, days, occupied):
    fields = workflow.day_select(sorted(set(days) | {other["day"] for other in occupied}), "Neuer Öffnungstag")
    if occupied:
        swaps = ''.join(f'<option value="{other["id"]}:{other["revision"]}">{other["day"]}. Dezember · {p.h(workflow.draft(other).get("title") or "Entwurf")}</option>' for other in occupied)
        fields += ('<label>Bei belegtem Tag den anderen Beitrag wählen<select name="swap"><option value="">Kein Tausch</option>' + swaps + '</select></label>'
                   + p.check("Beide Öffnungstage tauschen", "confirm_swap"))
    return fields


def mail_preview(req, row, form, message, waive, checks):
    who, subject, text = message
    keys = ("revision", "decision", "day", "feedback", "waive", *(key for key, _ in checks))
    fields = ''.join(p.hidden(key, form[key]) for key in keys if key in form)
    caption = ACTIONS[form["decision"]]
    title = '<h1>Entscheidung und Rückmeldung prüfen</h1>'
    if waive:
        title += '<p>Die Redaktion bestätigt, dass die Erlaubnis vorliegt. Die Rechtebestätigung im Kalender bleibt offen.</p>'
    else:
        title += (f'<div class="card"><p><strong>{p.h(subject)}</strong><br>Empfänger: {p.h(who)}</p>'
                  f'<p class="content-text">{p.h(text)}</p></div>')
    return title + p.form(f'/beitrag/{row["id"]}', req.csrf, fields, p.button(caption + (" ohne Mail" if waive else " und Rückmeldung bestätigen"), "review_confirm"))
