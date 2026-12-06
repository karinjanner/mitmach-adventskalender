from html import escape

from .data import EMPTY_DOOR, FONTS, STYLES, ZONES
from .mail import LABELS


# Monolineare Zeichen in der Hauptfarbe: dieselben Formen tragen Logo, Kopfbereich und Beispieltürchen.
ICONS = {
    "kerze": '<path d="M22 30h20v22a3 3 0 0 1-3 3H25a3 3 0 0 1-3-3z"/><path d="M32 30v-6"/>'
             '<path d="M32 9c5 6 5 11 0 14-5-3-5-8 0-14z"/>',
    "stern": '<path d="M32 2v8"/><path d="m32 10 6 14 16 1-12 10 4 16-14-9-14 9 4-16-12-10 16-1z"/>',
    "baum": '<path d="M32 8 45 28h-7l11 18H15l11-18h-7z"/><path d="M32 46v10"/>',
    "brief": '<rect x="10" y="17" width="44" height="31" rx="3"/><path d="m11 19 21 16 21-16"/>',
    "tasse": '<path d="M14 26h30v14a12 12 0 0 1-12 12h-6a12 12 0 0 1-12-12z"/><path d="M44 30h3a6 6 0 0 1 0 12h-3"/>'
             '<path d="M24 10c-3 4 3 6 0 10M34 10c-3 4 3 6 0 10"/>',
}
SAMPLE_ICONS = {1: "kerze", 2: "stern", 3: "baum", 4: "brief", 5: "tasse"}


def icon(name, css="line-art", label=""):
    access = f' role="img" aria-label="{h(label)}"' if label else ' aria-hidden="true"'
    return (f'<svg class="{css}" viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="2.4" '
            f'stroke-linecap="round" stroke-linejoin="round"{access}>{ICONS[name]}</svg>')


def scene():
    """Kopfbereich ohne Fotomotiv: fünf Zeichen auf einer ruhigen Linie."""
    items = "".join(f'<svg x="{x}" y="{y}" width="{size}" height="{size}" viewBox="0 0 64 64">{ICONS[name]}</svg>'
                    for name, x, y, size in (("baum", 6, 46, 78), ("kerze", 86, 62, 62), ("stern", 150, 2, 58),
                                             ("tasse", 212, 66, 60), ("brief", 278, 64, 66)))
    return ('<svg class="hero-scene" viewBox="0 0 350 130" fill="none" stroke="currentColor" stroke-width="2.4" '
            'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            f'{items}<path d="M0 117c70-6 140 4 210-2s110-4 140 0"/></svg>')


def h(value):
    return escape(str(value if value is not None else ""), quote=True)


def hidden(name, value):
    return f'<input type="hidden" name="{h(name)}" value="{h(value)}">'


def field(label, name, current=None, kind="text", maximum=None, required=False, extra=""):
    limit = f' maxlength="{maximum}"' if maximum else ""
    flag = " required" if required else ""
    if kind == "textarea":
        control = f'<textarea name="{h(name)}" rows="5"{limit}{flag}>{h(current)}</textarea>'
    else:
        control = f'<input name="{h(name)}" type="{kind}" value="{h(current)}"{limit}{flag} {extra}>'
    return f'<label>{h(label)}{control}</label>'


def check(label, name, active=False):
    return f'<label class="check"><input type="checkbox" name="{h(name)}" value="1"{" checked" if active else ""}> {h(label)}</label>'


def upload(label, name, accepted="image/png,image/jpeg,image/webp"):
    return f'<label>{h(label)}<input type="file" name="{h(name)}" accept="{h(accepted)}"></label>'


def form(action, csrf, body, buttons, multipart=False):
    encoding = ' enctype="multipart/form-data"' if multipart else ""
    return f'<form class="form" action="{h(action)}" method="post"{encoding}>{hidden("csrf", csrf)}{body}<div class="actions">{buttons}</div></form>'


def button(label, action=None, secondary=False):
    value = f' name="action" value="{h(action)}"' if action else ""
    style = ' class="secondary"' if secondary else ""
    return f'<button type="submit"{value}{style}>{h(label)}</button>'


def page(config, title, body, csrf="", admin=False, demo=False, preview=False, *, track=False, embed=False):
    nav = '<a href="/">Kalender</a>'
    if admin:
        nav = ('<a href="/pflege">Einrichtung</a><a href="/pflege/tuerchen">Türchen</a>'
               '<a href="/pflege/eingang">Posteingang</a><a href="/pflege/beitraege">Beiträge</a><a href="/vorschau">Vorschau</a>'
               f'<form method="post" action="/abmelden">{hidden("csrf", csrf)}<button class="nav-button">Abmelden</button></form>')
    elif config["public"] and config["submissions"]:
        nav += '<a href="/mitmachen" data-event="participation_open">Beitrag einreichen</a>'
    footer = '<a href="/pflege">Zum Pflegebereich</a>' if not embed else '<a href="/" target="_blank" rel="noopener">Kalender öffnen</a>'
    if admin:
        footer += '<a href="/pflege/statistik">Statistik</a><a href="/pflege/verteiler">Mail-Verteiler</a>'
    if track:
        footer += '<button type="button" class="nav-button" id="statistics-choice" aria-pressed="false">Statistik erlauben</button>'
    metadata = f'<meta name="advent-csrf" content="{h(csrf)}" data-statistics="{int(track)}">'
    embed_flag = ' data-embed="1"' if embed else ''
    if config.get("imprint"):
        footer += f'<a href="{h(config["imprint"])}">Impressum</a>'
    if config.get("community"):
        footer += f'<a href="{h(config["community"])}" data-event="community_click">Zur Community</a>'
    if config.get("mail_signups") and config["public"] and not admin and not preview:
        footer += '<a href="/kalender-mails" data-event="mail_intent">Kalender-Mails und Newsletter</a>'
    if config["privacy"]:
        footer += f'<a href="{h(config["privacy"])}">Datenschutzhinweise</a>'
    logo = '<span class="brand-mark">' + icon("stern") + '</span>'
    if config["logo"] and (config["public"] or admin):
        source = "/vorschau/logo" if admin else "/logo"
        logo = f'<img class="brand-logo" src="{source}" alt="">'
    demo_label = '<p class="banner">Beispielkalender · Verwende hier nur erfundene Angaben.</p>' if demo else ""
    preview_label = '<p class="banner">Geschützte Vorschau · Hier können auch Entwürfe erscheinen.</p>' if preview else ""
    return f'''<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(title)} · {h(config['title'])}</title>{metadata}<link rel="stylesheet" href="/static/stil.css">
<link rel="stylesheet" href="/gestaltung.css"><script src="/static/kalender.js" defer></script></head>
<body{embed_flag}><a class="skip" href="#inhalt">Zum Inhalt</a><header class="top wrap">
<a class="brand" href="/">{logo}<span>{h(config['title'])}</span></a><nav aria-label="Hauptmenü">{nav}</nav></header>
<main class="wrap" id="inhalt">{demo_label}{preview_label}{body}</main><footer class="wrap">{footer}</footer></body></html>'''


def settings(config, csrf, mode, note=""):
    fields = field("Wie heißt dein Kalender?", "title", config["title"], maximum=100, required=True)
    fields += field("Was erwartet deine Community? (optional)", "intro", config["intro"], "textarea", 500)
    fields += '<div class="fields two">' + field("Kalenderjahr", "year", config["year"], "number", required=True, extra='min="2020" max="2100"')
    timezone = field("Zeitzone für die tägliche Öffnung", "timezone", config["timezone"], maximum=65, required=True, extra='list="zeitzonen"')
    fields += timezone + '<datalist id="zeitzonen">' + "".join(f'<option value="{h(zone)}">' for zone in ZONES) + '</datalist></div>'
    fields = '<fieldset><legend>1. Kalenderdaten</legend><p class="hint">Die Türchen öffnen vom 1. bis 24. Dezember jeweils um Mitternacht in dieser Zeitzone.</p>' + fields + '</fieldset>'
    colors = ''.join(field(label, name, config[name], "color") for name, label in
                     (("primary", "Hauptfarbe"), ("accent", "Helle Zweitfarbe"), ("background", "Hintergrund")))
    current = {key: config[key].lower() for key in ("background", "primary", "accent")}
    chosen = next((key for key, (_, palette) in STYLES.items() if palette == current), "")
    styles = '<option value="">Eigene Farben (unten einstellen)</option>' + ''.join(
        f'<option value="{key}"{" selected" if key == chosen else ""}>{h(label)}</option>' for key, (label, _) in STYLES.items())
    options = ''.join(f'<option value="{key}"{" selected" if key == config["font"] else ""}>{h(label)}</option>' for key, label in FONTS.items())
    logo = check("Vorhandenes Logo entfernen", "remove_logo") if config["logo"] else ""
    hero = check("Vorhandenes Kopfbild entfernen", "remove_hero") if config.get("hero") else ""
    fields += (f'<fieldset><legend>2. Gestaltung</legend><label>Stilvorlage<select name="style">{styles}</select></label>'
               '<p class="hint">Eine Stilvorlage setzt alle drei Farben. Für eigene Markenfarben „Eigene Farben“ wählen. '
               'Die Hauptfarbe trägt Schrift, Linien, Buttons und das heutige Türchen, die helle Zweitfarbe ruhige Flächen.</p>'
               f'<div class="fields colors">{colors}</div>'
               f'<label>Schrift für Überschriften<select name="font">{options}</select></label>'
               + upload("Eigenes Logo (optional, PNG/JPG/WebP bis 2 MB)", "logo") + logo
               + upload("Eigenes Kopfbild (optional, ersetzt die Strichzeichnung, PNG/JPG/WebP bis 2 MB)", "hero") + hero + '</fieldset>')
    participation = {"direct":"Persönlicher Zugang und freie Tageswahl", "application":"Persönlicher Zugang und Teilnahme anfragen",
                     "form":"Kurzes Einreichen ohne Konto", "both":"Persönlicher Zugang und zusätzlich kurzes Formular"}
    options = ''.join(f'<option value="{key}"{" selected" if key == config["participation"] else ""}>{h(label)}</option>' for key, label in participation.items())
    fields += ('<fieldset><legend>3. Sichtbarkeit und Teilnahme</legend>'
               + f'<label>Mitmach-Ablauf<select name="participation">{options}</select></label>'
               + field("Mitmachregeln für deine Community", "rules", config["rules"], "textarea", 3000)
               + field("Reservierte Dezembertage (optional, z. B. 1, 24)", "reserved", config["reserved"], maximum=100)
               + field("Letzter Tag mit verfügbaren Beiträgen (optional)", "archive_until", config["archive_until"], "date")
               + '<p class="hint">Prüfe zuerst die Vorschau. Wenn du bereit bist, öffne den Kalender für Besucherinnen und Besucher.</p>'
               + field("Link zu Datenschutzhinweisen (Pflicht bei Einreichungen)", "privacy", config["privacy"], "url", 1000)
               + check("Kalender öffentlich anzeigen", "public", config["public"])
               + check("Einreichungsformular öffnen", "submissions", config["submissions"]) + '</fieldset>')
    fields += ('<fieldset><legend>4. Website, Mails und Statistik</legend>'
               + field("Impressum (HTTPS-Adresse)", "imprint", config["imprint"], "url", 1000)
               + field("Community-Website (HTTPS-Adresse)", "community", config["community"], "url", 1000)
               + field("Website für Einbettung (nur HTTPS-Ursprung)", "embed_origin", config["embed_origin"], "url", 1000)
               + check("Getrennte Anmeldung für Advent-Mails und Newsletter anbieten", "mail_signups", config["mail_signups"])
               + field("Externe Anmeldung für Advent-Mails (optional)", "advent_form", config["advent_form"], "url", 1000)
               + field("Externe Anmeldung für Newsletter (optional)", "newsletter_form", config["newsletter_form"], "url", 1000)
               + check("Freiwillige Kalenderstatistik anbieten", "statistics", config["statistics"]) + '</fieldset>')
    return ('<section class="heading"><h1>Deinen Kalender einrichten</h1>'
            '<p>Kalenderdaten und Design festlegen, Türchen vorbereiten und die Vorschau prüfen.</p></section>'
            + notice(note) + form("/pflege", csrf, fields, button("Einstellungen speichern")
                                  + '<a class="button secondary" href="/vorschau">Vorschau öffnen</a>', True)
            + '<section class="card mail"><h2>Benachrichtigungen</h2>'
              f'<p>{h(LABELS.get(mode, "SMTP aktiv · Hinweis bei neuer Einreichung"))}</p>'
            + form("/pflege/mailtest", csrf, "", button("Benachrichtigung testen", secondary=True)) + '</section>')


def notice(message):
    return f'<p class="notice" role="status">{h(message)}</p>' if message else ""


def picture(draft, day, preview=False, options=""):
    if not draft or not draft["image"]:
        return "", ""
    root = "/vorschau" if preview else ""
    return f'{root}/bild/{day}{options}', draft["alt"]


def calendar(config, doors, today, preview=False, draft_mode=False, options=""):
    year = config["year"]
    root = "/vorschau" if preview else ""
    cards = []
    for day, state, draft in doors:
        url, _ = picture(draft, day, preview, options)
        when = "Heute · Türchen öffnen" if state == "today" else "Beitrag ansehen"
        if state in {"open", "today", "draft"}:
            label = "Entwurf ansehen" if state == "draft" else when
            art = icon(SAMPLE_ICONS[draft["sample"]]) if draft and draft.get("sample") in SAMPLE_ICONS else ""
            image = f'<img src="{h(url)}" alt="" loading="lazy">' if url else f'<span class="tile-art" aria-hidden="true">{art}</span>'
            next_label = f' data-today="{day}"' if state == "today" else ""
            card_action = f' data-open-door="{day}"' if not preview else ""
            cards.append(f'<li><a class="door {state}"{next_label}{card_action} href="{root}/tuerchen/{day}{h(options)}" aria-label="Türchen {day}, {label}">'
                         f'{image}<span class="day">{day:02}</span><span class="door-label">{label}</span></a></li>')
        else:
            label = {"future": "Öffnet später", "expired": "Verfügbarkeit beendet"}.get(state, "Noch ohne Beitrag")
            event = {"future": "door_too_early", "expired": "door_expired"}.get(state, "door_empty")
            cards.append(f'<li><button type="button" class="door {state}" data-event="{event}" data-door-hint="{day}" '
                         f'data-state="{state}" aria-label="Türchen {day}, {label}"><span class="day">{day:02}</span><span class="door-label">{label}</span></button></li>')
    if preview:
        live = "" if draft_mode else " selected"
        draft = " selected" if draft_mode else ""
        control = f'''<form class="preview-date" action="/vorschau"><label>Testdatum
<input name="datum" type="date" value="{today.isoformat()}" required></label>
<label>Ansicht<select name="ansicht"><option value="freigabe"{live}>Wie öffentlich</option>
<option value="entwurf"{draft}>Alle Entwürfe</option></select></label><button>Vorschau aktualisieren</button></form>'''
    else:
        control = ""
    dialog = ('<dialog class="door-dialog" id="door-dialog"><div class="dialog-top">'
              '<button type="button" class="secondary" id="dialog-close">Schließen</button></div>'
              '<div id="dialog-content" aria-live="polite"></div></dialog><p id="door-notice" role="status" class="toast" hidden></p>')
    if config.get("hero") and (config["public"] or preview):
        art = f'<img class="hero-image" src="{"/vorschau" if preview else ""}/kopfbild" alt="">'
    else:
        art = scene()
    return (f'<section class="hero" data-section="hero"><div class="hero-copy"><p class="season">1.–24. Dezember {year}</p>'
            f'<h1>{h(config["title"])}</h1><p>{h(config["intro"])}</p></div><div class="hero-art">{art}</div></section>'
            + control + f'<section class="calendar" data-section="calendar"><h2>Die 24 Türchen</h2><ol class="doors" data-storage="{h(config["instance"])}:{year}">'
            + ''.join(cards) + '</ol></section>' + dialog)


def attachment_label(draft, *, use_default=True):
    label = draft.get("link_label")
    if label and label != "Freebie öffnen":  # Vorbelegung früherer Entwürfe.
        return label
    if not use_default:
        return ""
    return "Datei herunterladen" if draft.get("download") else "Link öffnen"


def door_page(day, draft, preview=False, options="", neighbors=()):
    root = "/vorschau" + options if preview else "/"
    url, alt = picture(draft, day, preview, options)
    image = f'<img class="article-image" src="{h(url)}" alt="{h(alt)}">' if url else ""
    if not url and draft.get("sample") in SAMPLE_ICONS:
        image = f'<div class="article-art">{icon(SAMPLE_ICONS[draft["sample"]], label=draft["alt"])}</div>'
    author_text = h(draft["author"])
    if draft.get("website") and author_text:
        author_text = f'<a href="{h(draft["website"])}" data-event="door_author_click" rel="noreferrer">{author_text}</a>'
    author = f'<p class="byline">Von {author_text}</p>' if author_text else ""
    label = h(attachment_label(draft))
    file_root = "/vorschau" if preview else ""
    if draft.get("download"):
        link = f'<p><a class="button" data-event="freebie_download_click" href="{file_root}/datei/{day}{h(options)}">{label}</a></p>'
    elif draft.get("link"):
        link = f'<p><a class="button" data-event="freebie_link_click" rel="noreferrer" href="{h(draft["link"])}">{label}</a></p>'
    else:
        link = ""
    edit = f'<p><a href="/pflege/tuerchen/{day}">Dieses Türchen bearbeiten</a></p>' if preview else ""
    previous = max((value for value in neighbors if value < day), default=None)
    following = min((value for value in neighbors if value > day), default=None)
    browse = []
    path = "/vorschau" if preview else ""
    for number, name in ((previous, "Vorheriges Türchen"), (following, "Nächstes Türchen")):
        if number:
            browse.append(f'<a href="{path}/tuerchen/{number}{h(options)}" data-browse="{number}">{name}</a>')
    arrows = '<nav aria-label="Andere Türchen">' + ''.join(browse) + '</nav>' if browse else ""
    return (f'<a class="back" href="{h(root)}">← Zur Kalenderübersicht</a>{edit}'
            f'<article class="card article" data-door-card="{day}"><p class="season">{day}. Dezember</p>'
            f'<h1>{h(draft["title"])}</h1>{author}{image}'
            f'<p class="content-text">{h(draft["text"])}</p>{link}{arrows}</article>')


def content_fields(draft):
    return (field("Titel", "title", draft.get("title"), maximum=110)
            + field("Beitrag", "text", draft.get("text"), "textarea", 5000)
            + field("Name für die öffentliche Anzeige (optional)", "author", draft.get("author"), maximum=100)
            + field("Link zum Beitrag (optional)", "link", draft.get("link"), "url", 1000))


def submit_page(config, csrf, request_token, entered=None, *, path="/mitmachen"):
    draft = entered or {}
    fields = hidden("request", request_token) + content_fields(draft)
    fields += field("E-Mail für Rückfragen (optional, nur im Pflegebereich)", "email", draft.get("email"), "email", 254)
    fields += ('<label class="check"><input type="checkbox" name="rights" value="1" required> Ich darf den Beitrag teilen '
               'und bin damit einverstanden, dass der Kalender ihn nach der Prüfung mit dem angegebenen Namen veröffentlicht.</label>')
    if config["privacy"]:
        fields += f'<p><a href="{h(config["privacy"])}">Datenschutzhinweise zur Einreichung lesen</a></p>'
    return ('<section class="heading"><h1>Beitrag einreichen</h1><p>Teile eine Idee, einen Gruß oder etwas anderes für deine Community. '
            'Die Redaktion prüft deinen Beitrag und kann ihn einem Türchen zuordnen.</p></section>'
            + form(path, csrf, fields, button("Beitrag einreichen")))


def door_list(entries):
    lines = []
    for day, draft, published in entries:
        status = "Freigegeben" if published else "Entwurf" if draft != EMPTY_DOOR else "Leer"
        if published and draft != published:
            status = "Freigegeben · neuer Entwurf"
        lines.append(f'<li><a href="/pflege/tuerchen/{day}"><span>{day:02} · {h(draft["title"] or "Türchen")}</span><small>{status}</small></a></li>')
    return ('<section class="heading"><h1>Türchen pflegen</h1><p>Wähle ein Türchen, um Inhalte zu bearbeiten, '
            'als Entwurf zu speichern und gezielt freizugeben.</p></section><ul class="rows">' + ''.join(lines) + '</ul>')


def door_edit(day, draft, published, revision, csrf, note="", error=""):
    status = "Freigegeben" if published else "Entwurf"
    if published and draft != published:
        status += " · öffentlicher Stand und Entwurf unterscheiden sich"
    fields = hidden("revision", revision) + content_fields(draft)
    if draft["image"]:
        fields += f'<img class="editor-image" src="/vorschau/bild/{day}" alt="{h(draft["alt"])}">'
    elif draft["sample"] in SAMPLE_ICONS:
        fields += f'<div class="editor-art">{icon(SAMPLE_ICONS[draft["sample"]], label="Beispielzeichen")}</div>'
    fields += upload("Türchenbild (PNG/JPG/WebP bis 2 MB)", "image")
    fields += field("Alternativtext zum Bild", "alt", draft["alt"], maximum=180)
    if draft["image"] or draft["sample"]:
        fields += check("Vorhandenes Bild entfernen", "remove_image")
    buttons = button("Entwurf speichern", "save") + button("Diese Fassung freigeben", "publish", True)
    if published:
        buttons += button("Freigabe zurückziehen", "withdraw", True)
    error_html = f'<p class="error" role="alert">{h(error)}</p>' if error else ""
    return (f'<a class="back" href="/pflege/tuerchen">← Alle Türchen</a><section class="heading"><h1>Türchen {day}</h1>'
            f'<p>{h(status)}</p><a href="/vorschau/tuerchen/{day}">Gespeicherten Entwurf ansehen</a></section>' + notice(note)
            + error_html + form(f"/pflege/tuerchen/{day}", csrf, fields, buttons, True))


STATES = {"new": "Neu", "reviewed": "In Prüfung", "assigned": "Zugeordnet", "declined": "Abgelehnt"}


def inbox(rows):
    lines = []
    for row, body in rows:
        status = STATES[row["status"]] + (f' · Türchen {row["day"]}' if row["day"] else "")
        lines.append(f'<li><a href="/pflege/eingang/{row["id"]}"><span>{h(body["title"])}</span><small>{h(status)}</small></a></li>')
    return ('<section class="heading"><h1>Posteingang</h1><p>Beiträge prüfen und einem freien Türchen zuordnen.</p></section>'
            + ('<ul class="rows">' + ''.join(lines) + '</ul>' if lines else '<p class="card">Es sind noch keine Beiträge eingegangen.</p>'))


def inbox_edit(row, draft, free_days, csrf, note="", error=""):
    identifier = row["id"]
    contact = h(row["email"]) or "Ohne Kontaktangabe"
    status = h(STATES[row["status"]])
    link = f' · <a href="/pflege/tuerchen/{row["day"]}">Türchen {row["day"]} bearbeiten</a>' if row["day"] else ""
    heading = (f'<a class="back" href="/pflege/eingang">← Posteingang</a><section class="heading"><h1>Einreichung bearbeiten</h1>'
               f'<p>{status}{link}</p><p>Kontakt nur für die Redaktion · {contact}<br>Benachrichtigung · {h(LABELS[row["mail"]])}</p></section>')
    fields = hidden("revision", row["revision"]) + content_fields(draft)
    buttons = button("Prüffassung speichern", "save")
    if row["day"]:
        fields += '<p class="hint">Änderungen an der öffentlichen Fassung nimmst du am zugeordneten Türchen vor.</p>'
    else:
        buttons += button("Beitrag ablehnen", "decline", True)
        if free_days:
            fields += ('<label>Freies Türchen<select name="day"><option value="">Bitte wählen</option>'
                       + ''.join(f'<option value="{day}">{day}. Dezember</option>' for day in free_days) + '</select></label>')
            fields += '<p class="hint">Die Zuordnung erstellt einen Türchenentwurf. Die Freigabe erfolgt am Türchen.</p>'
            buttons += button("Türchen zuordnen", "assign", True)
    removal = (form(f"/pflege/eingang/{identifier}", csrf, hidden("revision", row["revision"]),
                    button("Einreichung dauerhaft löschen", "delete", True)) if row["status"] in {"declined", "assigned"} else "")
    error_html = f'<p class="error" role="alert">{h(error)}</p>' if error else ""
    return heading + notice(note) + error_html + form(f"/pflege/eingang/{identifier}", csrf, fields, buttons) + removal


def settings_input(config, form):
    entered = dict(config)
    for key in ("title", "intro", "year", "timezone", "privacy", "font", "primary", "accent", "background", "participation", "rules", "reserved", "archive_until", "imprint", "community", "embed_origin", "advent_form", "newsletter_form"):
        if key in form:
            entered[key] = form[key]
    return dict(entered, public=form.get("public") == "1", submissions=form.get("submissions") == "1")


def door_input(draft, form):
    return dict(draft, **{key: form[key] for key in ("title", "text", "author", "link", "alt") if key in form})
