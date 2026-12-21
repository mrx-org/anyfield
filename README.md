# anyfield v4 (Studie)

Neubau von anyfield als UI-Schicht über den MRX-MCP-Tools des Gateways: kleine,
modulare UI-Tools (Phantom-Auswahl, FOV-Planer). Jedes läuft ohne Session (Ergebnis
zurück in den Chat), mit Session (Auswahl im Session-Zustand, geteilt mit Website und
KI) und auf der Website. Plan und Design: Linear
[MRX-71](https://linear.app/mrx-org/issue/MRX-71/studie-anyfield-redesign-v4-mit-mcp-state-server),
Leitbild [MRX-74](https://linear.app/mrx-org/issue/MRX-74/anyfield-modulare-ui-tools-auf-den-mrx-mcp-tools-session-optional).

Produktiv: `https://app.anyfield.net` (Website, Login, MCP-Endpunkt `/mcp`;
Env `ANYFIELD_PUBLIC_URL`), auf Modal in Region eu-west. Ein Cloudflare Worker leitet
die Domain an die modal.run-URL weiter (die der Deploy meldet) und setzt
`X-Original-Host: app.anyfield.net`; daraus nimmt der Server den öffentlichen Host
(Modal verwirft `X-Forwarded-Host`/`-Proto`; `X-Forwarded-Host` wird gelesen, wo er ankommt). Seiten, die für
einen anderen Host angefragt werden (z. B. direkt modal.run), leiten auf
`app.anyfield.net` um, denn nur dort klappt der Login (Token-Audience, CORS bei AuthKit).
Das MRX-Gateway liegt unter `https://mcp.anyfield.net/mcp`; Tokens dafür tauscht
anyfield mit `resource=https://mcp.anyfield.net/mcp`.

## Zugriff

| Was | Wie |
| -- | -- |
| Alles unter `/mcp` | Login über WorkOS AuthKit (GitHub oder E-Mail), für jede Anfrage. Ohne gültigen Token antwortet der Server mit 401, und der MCP-Client (Claude, die Website) startet OAuth. |
| Projekte auflisten, anzeigen, anlegen, umbenennen, löschen | Nur die eigenen. |
| Alle anderen Tools | Mit Session der Session-Key als Tool-Parameter `session_key`: Wer ihn kennt und angemeldet ist, darf die Session lesen und ändern, ihren Verlauf und die anderen Sessions des Projekts sehen und abzweigen; er lässt sich teilen. |

Web-App: `/` zeigt das Wort anyfield und darunter den Rahmen von `open_home`. Ohne Anmeldung sind darin nur der Knopf „Anmelden“ und daneben der Info-Knopf (Impressum, Datenschutz, Lizenzen; ohne Login erreichbar, der Text liegt im Frontend). Liegt schon ein Token (oder die Seite kommt vom Login zurück), steht dort „Anmeldung …“, bis `list_projects` antwortet; danach das Tool selbst (Einstellungen und Projekte). `/s/{key}` öffnet die Session ohne Kopfzeile und ohne Rahmen um den Workspace; ohne Token schickt die Seite den Browser erst zu WorkOS und kommt danach auf denselben Link zurück. Die Seiten selbst (`/`, `/s/{key}`, `/assets`) sind ohne Login abrufbar, sie enthalten keine Daten. „anyfield“ im Home geht zurück zu `/`.

## Projekte, Sessions, Verlauf

Ein **Projekt** (Name, Eigentümer) hält einen Baum von Zuständen: jeder Knoten ist
`{parent, state, change, actor, time}`, adressiert über den Hash darüber, unveränderlich;
dazu die Blätter (Enden der Zweige). Eine **Session** ist ein benannter Pointer (`head`)
in diesen Baum, wie ein Git-Branch, mit Farbe; ein Projekt hat beliebig viele.

- Jede Änderung wird automatisch zum Knoten (keine Commit-Messages). Dieselbe Änderung
  (gleiche Schlüssel, z. B. `fov.center_mm`) vom selben Akteur innerhalb von 5 s ersetzt
  den letzten Knoten, solange er ein Blatt ist, auf das keine andere Session zeigt: ein
  FOV-Ziehen ist ein Schritt. Der Client sendet trotzdem sofort (Live-Sync bleibt).
- Akteur: der anyfield-Client (`_meta` `anyfield/client`: `anyfield-web`, die MCP Apps),
  sonst der Name des MCP-Clients, mit Login der Nutzer.
- `undo`, `redo`, `goto_state` verschieben nur den Pointer der eigenen Session; Redo an
  einer Gabelung folgt dem Zweig, aus dem sie zurückkam. Eine Änderung nach Undo
  verzweigt. Mehrere Nutzer derselben Session hängen linear an.
- `create_session` zweigt ab: eine neue Session (eigener Key) an einem beliebigen Knoten.
  `delete_session` entfernt nur den Pointer; hat ein Projekt keine Session mehr, legt der
  Server `default` auf das neueste Blatt an (auch `list_projects`). Nichts wird aufgeräumt.
- Das **History-Tool** (`history`, `open_history`) zeigt den Baum wie `git log --graph`,
  neueste oben, die Sessions als farbige Marken; Klick springt, oben Undo und Redo. Mit
  `sessions` (Standard) auch Wechsel der Session, Abzweigen, Umbenennen, Löschen; im Chat
  setzt die KI `sessions=false`, damit der Nutzer auf ihrer Session bleibt. Gewechselt wird
  über die Hülle (`Selection.navigate`: Website navigiert, MCP App bindet neu).

Gespeichert als `p:<id>`, `n:<projekt>:<hash>`, `s:<key>`, `o:<owner>` (Projekt-IDs).

## Log der Aufrufe (Debugging)

Jeder Tool-Aufruf für eine Session landet im **Log ihres Projekts**, egal ob von der
Website, einer MCP App oder einer KI (`calllog.py`, eine FastMCP-Middleware). Ein Eintrag
nennt `tool`, `args` (ohne Key, je Argument höchstens 2000 Zeichen), `actor` (wie im
Verlauf), `app` und `instance` (welche anyfield-App, welche Seite), `ms`, `rev`, `change`
(geänderte Schlüssel), `node` (der Zustand im Verlauf, zu dem der Aufruf führte), `gateway`
(die Aufrufe ans Gateway mit Dauer und Fehler) und `error` (mit `stack`, wenn es kein
`ToolError` war).

- Die Session eines Aufrufs ist sein `session_key`, sonst die Session, die die aufrufende
  Seite oder App zeigt: Frontend schickt sie in `_meta` mit (`anyfield/session`, dazu
  `anyfield/tool`, `anyfield/instance`; `CallContext` in `src/lib/client/transport.ts`).
- Geheimnisse stehen nie im Log: jeder Wert unter dem Schlüssel `token` (der Scanner-Token
  einer Konfiguration, in `args` von `patch_state` wie in den Gateway-Aufrufen) wird `***`
  (`scanner.mask`); ebenso im Snapshot und Kontext eines Feedbacks.
  So landen auch Aufrufe ohne Key im Log, z. B. `get_phantom_maps`. Ohne Session wird nichts
  geloggt. Im Web-Workspace teilen sich die Panels eine Seite: welches Panel einen
  `patch_state` auslöste, zeigt nur `change`.
- Derselbe Aufruf kurz hintereinander (gleiches Tool, Akteur, Instanz, Ergebnis, < 5 s) ist
  ein Eintrag mit `count`: ein FOV-Ziehen ist eine Zeile. Polls fehlen (`get_state` mit
  `known_rev`, `get_history`, `get_measurement` und `list_measurements` aus der UI, das Log selbst).
- **Ereignisse** ohne Tool-Aufruf meldet die UI mit `log_event` (`error`, `warning`, `info`,
  `action`): nicht abgefangene Fehler im Browser, Karten, die NiiVue nicht laden konnte, der
  Wechsel der Ebene im Viewer (`src/lib/events.ts`, `report()`; höchstens 30 pro Minute).
  Eine KI kann so auch notieren, was sie vorhat.
- Lesen: `get_session_log` (eigene Session oder `all_sessions`, Filter `tool`, `actor`,
  `errors_only`; mit `cursor` nur Neues, mit `before` ältere). Anzeigen: `open_log_viewer`
  bzw. Workspace-Panel `log_viewer`, live, mit Filter (Routine-Aufrufe wie `get_layout`
  ausgeblendet, zuschaltbar) und Details; Aufrufe, die ans Gateway gingen, in der
  Sekundärfarbe mit Wolke.
- Gespeichert im Modal Dict `anyfield-logs`, nicht auf dem Volume: Chunks
  `lc:<projekt>:<n>` zu 100 Einträgen, höchstens 100 pro Projekt; Einträge verfallen nach
  7 Tagen ohne Zugriff. Jeder Container belegt seine Chunks atomar und schreibt sie höchstens
  einmal pro Sekunde. Mit dem Projekt wird auch sein Log gelöscht. Kein Teil des
  Session-Zustands, daher keine Migration.

## Feedback

Nutzer:innen (Workspace-Panel und MCP App `open_feedback`) und KIs
(`send_feedback`) schicken dem Team einen Freitext und optional eine Stimmung (1–5).
Mitgesendet werden der Login (WorkOS-ID und E-Mail), der Client
(wie im Verlauf) und bei einer Session ein Snapshot: Key, Name, Projekt, Zustand, die
letzten 10 Schritte des Verlaufs (nur geänderte Keys, Akteur, Zeit) und die letzten
5 Fehler aus dem Log (ohne Stack), gekürzt auf 20 000 Zeichen. Ohne Session schickt die
UI ihren lokalen Zustand als `context`. Das Formular weist darauf hin.

Gespeichert wird je Feedback eine JSON-Datei auf dem Volume `anyfield-state`, unter
`feedback/<JJJJ-MM>/<Zeit>-<id>.json`, geschrieben einmal und nie wieder gelesen. Es gibt
kein Tool zum Lesen, auch nicht für die eigenen Einträge. Abholen:

```sh
modal volume get anyfield-state feedback ./feedback
```

## KI-Chat

Das Workspace-Panel „KI-Chat“ (`chat`, nur mit Session, nur auf der Website) schickt
Nachrichten an einen **Cursor Cloud Agent** ohne Repo. Der Agent bekommt die
anyfield-Tools als MCP-Server und arbeitet so in derselben Session wie die
Nutzer:innen. Seine Änderungen erscheinen in den anderen Tools, seine Aufrufe im
Log unter dem eigenen Login. Prototyp, Begründung in MRX-71.

- **Proxy:** Der Browser darf `api.cursor.com` nicht direkt aufrufen (CORS erlaubt nur
  Cursor und localhost). `backend/src/anyfield/agent.py` leitet unter `/agent/...` nur die
  Aufrufe des Chats weiter: Modelle, Agent anlegen, Folge-Nachricht, Stream (SSE),
  Abbrechen, Löschen. Ohne Login antwortet er mit 401.
- **Cursor-Key:** Er liegt nur im Browser (`localStorage`, `anyfield.cursor.key`) und geht
  mit jeder Anfrage als `X-Cursor-Key` mit. Der Proxy speichert und loggt ihn nicht.
  Erzeugt wird er im Cursor-Dashboard unter API Keys. Agents ohne Repo müssen für das
  Konto freigeschaltet sein.
- **Login des Agents:** Bei jeder Nachricht setzt der Proxy `mcpServers` selbst:
  `<ANYFIELD_PUBLIC_URL>/mcp` mit dem Token der Anfrage. Das Frontend erneuert das Token
  vorher (`Transport.bearer`). AuthKit-Tokens gelten 5 Minuten. Dauert ein Run länger,
  scheitern seine späteren anyfield-Aufrufe. Ein `mcpServers` vom Client wird verworfen.
- **Chat-Verlauf:** anyfield speichert die Chats pro Nutzer und Session, wie das
  Layout. Sie lassen sich in jedem Browser öffnen (`chat_tools.py`).
  - Ablage im Store (Modal Dict `anyfield-sessions`, dauerhaft auf dem Volume
    `anyfield-state`):
    - `c:<user>:<session>`: die Liste `{agent_id, title, url, updated}`,
    - `ct:<user>:<session>:<agent_id>`: der Verlauf des Chats.
  - Nicht im Session-Zustand: kein Undo, keine Schritte im Verlauf. Andere mit der Session
    sehen die Chats nicht, der Agent gehört ohnehin zum eigenen Cursor-Konto.
  - Wird die Session gelöscht, gehen ihre Chats mit (Nutzerliste `l:<session>`).
  - Das Panel speichert nach jeder Antwort (`save_chat`), der Verlauf wird dabei
    überschrieben. Tool-Ein- und -Ausgaben werden auf 2000 Zeichen gekürzt, höchstens
    1 MB pro Chat.
  - `list_chats`, `get_chat`, `delete_chat`: Löschen ist endgültig, der Agent bei Cursor
    bleibt bestehen.
  - Bekommt das Fenster den Fokus zurück, liest das Panel die Liste neu. Hat ein anderer
    Browser den offenen Chat gespeichert (`updated` ist neuer), lädt es ihn neu.
  - Im Browser bleiben nur der Key, das Modell für neue Chats und der zuletzt offene Chat
    (`anyfield.chat.current.<key>`). Ältere Chats aus dem Browser übernimmt das Panel
    einmalig.
  - Weiterschreiben geht nur mit einem Key des Cursor-Kontos, dem der Agent gehört.
- **In Cursor öffnen:** Ein Knopf öffnet den Agent auf Cursors Seite. In Cursors Liste
  tauchen Agents aus der API nicht auf. Die URL kommt beim Anlegen mit (`agent.url`),
  bei älteren Chats holt das Panel sie über `GET /agents/{id}` nach.
- **Kosten:** Sie laufen über das Cursor-Konto der Nutzer:innen. Im Kontingent von Ultra
  sind nur Cursors eigene Modelle (Grok, Composer). Andere Modelle zahlt man zum
  API-Preis aus Guthaben.
- **Lokal:** Der Testserver leitet ohne Login weiter, aber ohne anyfield als MCP-Server,
  denn der Cloud-Agent erreicht keinen lokalen Server. Zum Messen von Antwortzeit und
  Erreichbarkeit dient `backend/scripts/agent_spike.py` (Anleitung im Skript).

## Info, Impressum, Lizenzen

Der Info-Knopf im Home-Tool öffnet einen Dialog (`InfoDialog.svelte`) mit
Danksagung, Impressum, Nutzungsbedingungen, Datenschutz und den Open-Source-Lizenzen.
Der Text ist Markdown und bleibt englisch (Rechtstext, wie in v3):

- `frontend/src/lib/info/info.md`: von Hand gepflegt. Ein Bild `logos/<name>.svg`
  zeigt je nach Farbschema `<name>-light.svg` oder `<name>-dark.svg` aus
  `frontend/src/lib/info/logos/`; jedes Logo braucht beide.
- `frontend/src/lib/info/licenses.md`: erzeugt, nicht von Hand ändern. Nach einer
  Änderung der Abhängigkeiten neu erzeugen: `cd frontend && pnpm licenses:md`. Das
  Frontend kommt aus `pnpm licenses list` (mit den Build-Tools), das Backend aus
  `uv export --no-dev` mit den Markern für Linux und den Lizenzen von PyPI.

## Tools

| Tool | Tools |
| -- | -- |
| Projekte (Login) | `list_projects`, `open_home`, `create_project`, `rename_project`, `delete_project` |
| Sessions, Verlauf | `list_sessions`, `create_session` (abzweigen), `rename_session`, `delete_session`, `get_history`, `undo`, `redo`, `goto_state`, `open_history` |
| Zustand | `get_state` (`at`: ein früherer Zustand), `patch_state` (JSON Merge Patch), `open_state` (JSON-Editor) |
| Dateien | `list_user_files`, `edit_user_files`, `create_file_upload_url`, `open_file_explorer` |
| Wiki | `list_wiki`, `read_wiki`, `get_wiki_graph`, `open_wiki` (für die UI, siehe unten) |
| FOV-Planer | `set_fov`, `move_fov`, `rotate_fov`, `open_fov_planner`, `open_fov_viewer` |
| Phantom (BIfTI) | `list_phantom_collections`, `list_phantoms`, `list_phantom_tissues`, `select_phantom`, `set_phantom_property`, `get_phantom_maps`, `get_phantom_zip`, `open_phantom_browser`, `open_nifti_viewer` |
| Einstellungen | `get_user_settings`, `set_user_settings` (pro Nutzer, siehe unten) |
| Log | `get_session_log`, `log_event`, `open_log_viewer` (siehe oben) |
| KI-Chat | `list_chats`, `save_chat`, `get_chat`, `delete_chat` (für das Chat-Panel, siehe „KI-Chat“) |
| Feedback | `send_feedback`, `open_feedback` (auch Workspace-Panel `feedback`; siehe oben) |
| Workspace | `open_workspace`, `get_layout`, `set_layout` (Anordnung pro Nutzer und Session, nicht im Zustand) |
| Messen | `run_measurement`, `get_measurement`, `list_measurements`, `cancel_measurement`, `apply_measurement_protocol`, `open_scanner`, `open_scanner_config` (siehe unten) |
| Sequenz | `list_sequence_sources`, `get_default_sequence_sources`, `get_sequence_sources`, `save_sequence_sources`, `list_sequences`, `get_sequence_params`, `get_sequence_code`, `select_sequence`, `open_sequence_browser`, `open_protocol`, `export_protocol`, `compute_fov` (alles vom Gateway, siehe unten) |

Der Session-Zustand ist ein kleines JSON nur mit der Auswahl, keine Daten:

```json
{
  "phantom": { "collection": "endres-brainweb-002", "name": "subj04-3T-1mm.json" },
  "tissues": ["GM", "WM"],
  "view": { "property": "T1" },
  "fov": { "center_mm": [0, 0, 10], "rotation_deg": [0, 0, 20], "size_mm": [220, 220, 60] },
  "matrix": [128, 128, 1],
  "sources": { "sha256": "<sha256 der sources.toml im CAS>" },
  "sequence": {
    "source": "anyseq",
    "pinned": { "type": "folder", "path": "https://github.com/mrx-org/anyfield/tree/<commit>/pypulseq/anyseq", "dependencies": ["numpy", "pypulseq==1.4.2.post2"], "python": "3.12" },
    "type": "py", "name": "gre_seq.py", "func": "seq_gre", "params": { "TE": 0.005 }
  },
  "scanner": {
    "config": { "name": "Simulation", "mode": "simulate" },
    "configs": { "Dry-Run": { "mode": "dry_run" }, "Simulation": { "mode": "simulate" } }
  },
  "measurements": []
}
```

`phantom: null` ist das Standard-Phantom `endres-brainweb-002` / `subj04-3T-1mm.json`
(vom Gateway wie jedes andere). Statt eines Katalog-Phantoms `{collection, name}` kann
`phantom` auch ein Phantom im CAS des Gateways sein: `{"sha256": "<hash>", "name": "x.zip"}`
(ein bifti-`.zip`, hochgeladen oder von `bifti_get_phantom`). Der Hash ist die Berechtigung:
Wer eine Session mit einem CAS-Phantom geteilt bekommt, sieht es. Per
`patch_state` beim Wechsel der Art das andere Feld auf `null` setzen (Merge Patch), z. B.
`{"phantom": {"sha256": "…", "name": "x.zip", "collection": null}}`. Karten und Wertebereiche liefert `get_phantom_maps`;
sie werden nicht gespeichert. `tissues` gehört zum Phantom: welche seiner Gewebe
betrachtet (und später simuliert) werden, Namen aus `list_phantom_tissues`, `null` für
alle. Gewählt wird es im Phantom-Browser oder mit `select_phantom` (`tissues`, mit Session
auch ohne Phantom für das aktuelle). Ein anderes Phantom setzt die Gewebe auf alle zurück,
außer sie werden mit ihm zusammen gesetzt. `view` gilt für alle Viewer der Session
(Eigenschaft, `set_phantom_property`). Die Ebene (`tra`, `cor`, `sag`, `3d`) wählt jeder
Viewer selbst; sie steht nicht im Zustand. Ebenso die Fensterung: Unter jedem Viewer
zeigt ein Histogramm die Werte des Volumens, seine zwei Linien (Min, Max) stellen das
Fenster ein, ebenso die zwei Felder darunter (Enter oder Verlassen; Komma oder Punkt) und
Rechtsklick ziehen im Bild. Ein neues Volumen beginnt nach Minimum und Maximum aller seiner
Werte (`defaultView` in `src/lib/histogram.ts`): nur Werte ≥ 0 → Achse [0, 1,1·max],
Fenster [0, max]; Werte beiderseits 0 → Achse [1,1·min, 1,1·max], Fenster [min, max]; nur
Werte ≤ 0 → Achse [1,1·min, 0], Fenster [min, 0]. Ein Fenster jenseits der Achse erweitert
sie; die Balken werden dafür nicht neu berechnet, nur schmaler. NiiVues eigenes Fenster
gilt nicht: Es sieht nur die mittlere Hälfte jeder Achse (`calMinMax`) und schnitt so z. B.
bei einer Reco Hintergrund und Schädel ab.

`open_*` zeigen in Clients mit MCP Apps das jeweilige Tool im Chat. Mit `session_key`
arbeitet es auf der Session; ohne wählt der Nutzer lokal, jede Änderung geht als
Kontext an das Modell (`updateModelContext`), „In den Chat“ schickt die Auswahl als
Nachricht. Die Apps haben keinen eigenen Rahmen und bitten den Host um keinen
(`_meta.ui.prefersBorder: false`); die Safe-Area-Ränder des Hosts (`safeAreaInsets`) werden
zu Innenabstand. Jede App meldet `availableDisplayModes: inline, fullscreen` und zeigt
oben rechts einen schwebenden Vollbild-Knopf (über dem Inhalt, ohne eigene Zeile), wo der Host Vollbild anbietet (der Workspace in seiner
Leiste). `select_phantom` geht auch ohne Session (prüft nur die Wahl). Die Website
zeigt unter `/s/{key}` den Workspace der Session (siehe unten). `open_home` braucht
ein Login und keine Session: Sprache, Farbschema, Hell/Dunkel und die Projekte des
angemeldeten Nutzers, jede Session mit `web_url`. Dieselbe Ansicht hängt die Website
auf `/` ein. Sie ist kein Workspace-Panel.

Der Phantom-Browser hat zwei Reiter: **Katalog** (bifti-Registry; darüber ein noch deaktiviertes Suchfeld und Aktualisieren) und **CAS**, die
File Explorer (`file_explorer`, siehe Datei-Tools) fest im Modus BIfTI, ohne Download; ein Klick
wählt das Phantom. Ein geteiltes CAS-Phantom, das nicht in den eigenen Dateien liegt,
steht dort nicht (MRX-90). Die KI findet BIfTIs mit `list_user_files(recursive=true, mode="bifti")`. Ob ein Zip ein
Phantom ist, zeigt sich erst beim Laden der Karten. Wer was listen darf, regelt das Gateway.

`sources` sind die Sequenz-Quellen der Session: eine `sources.toml` im CAS (Format: siehe
`get_default_sequence_sources`, je Quelle `name`, `type` `folder`/`file`/`module`/`cas`,
`path`, `description`, `dependencies`, `python`). Ein neues Projekt holt die
Standard-Quellen vom Gateway, legt sie im CAS ab (`files_upload`) und nimmt deren Hash;
`null` (Sessions von vor Schema 7, ohne Gateway) heißt ebenfalls die Standard-Quellen.
Das Projekt behält die Datei wie jede andere, auf die ein Zustand zeigt.
`save_sequence_sources` legt einen neuen Text ab, prüft ihn (`seq_list_sources`) und setzt
ihn mit Session als `sources`; `get_sequence_sources` gibt den Text der Session zurück.

`sequence` ist die gewählte Sequenz, `null` für keine: entweder aus einer **Quelle**
`{source, pinned, type, name, func}` (`source` der Name der Quelle in der `sources.toml`,
`pinned` das Quellobjekt gepinnt, wie `list_sequences` es liefert; `type` `py`, `ipynb`
oder `module`; `name` die Datei in der Quelle; `func` die Sequenzfunktion darin) oder eine
Datei im CAS `{sha256, type, name, func}` (`.seq` ohne `func`). Gewählt wird sie im
**Sequenz-Browser** (`sequence_browser`, `open_sequence_browser`) oder mit
`select_sequence`. Name und Herkunft der gewählten Sequenz stehen in einem Panel,
rechts daneben der Knopf **Quellen** (öffnet die `sources.toml` der Session im Editor;
**Speichern** legt sie im CAS ab, macht sie zu den Quellen der Session und lädt die
Sequenzen neu) und ein Icon, das Quellen und die Dateien der offenen Quelle neu lädt. Er hat einen Reiter je Quelle
(Dateien und ihre Funktionen als Baum, mit Suche und **Aktualisieren** daneben für die
Dateien dieser Quelle, schmal horizontal scrollbar) und einen Reiter **CAS** (Dateiliste im Modus
`sequence`: `.seq`, `.py`, `.ipynb`). Im Baum ist jede Datei aufklappbar, darunter ihre
Sequenzfunktionen. Eine Sequenz mit Protokollen ist selbst nicht wählbar: unter ihr
steht zuerst ihr Protokoll **Default** (die Sequenz mit ihren Defaults), dann die
Protokolle; sie hat ein anderes Icon als eine Sequenz ohne Protokolle. Ein Klick auf
eine Sequenz oder ein Protokoll (oder eine `.seq`-Datei) wählt sie. Fährt man über
eine Sequenz oder ein Protokoll, zeigt ein Tooltip den ganzen Docstring als Markdown
(der erste Absatz aus `list_sequences`), über eine Datei ihren Namen. Sequenzen ohne
Protokolle und Protokolle haben einen Info-Knopf (Docstring), die Dateien einen Quelltext-Knopf: Er öffnet die Datei im
Editor (`get_sequence_code`); Speichern lädt die bearbeitete Kopie in die eigenen
Dateien im CAS und wählt sie (mit der vorher gewählten Funktion, wenn es sie dort noch
gibt). Die Quelle selbst bleibt unverändert. Eine CAS-`.py`/`.ipynb`, ohne Funktion
gewählt (aus der Dateiliste), bekommt im Browser ihre Funktion.

Das **Protokoll** (`protocol`, `open_protocol`) zeigt die gewählte Sequenz mit dem ersten
Absatz ihres Docstrings und einer Eingabe je Parameter; Typ, Default und Doku (Markdown)
zeigt ein Tooltip auf dem Namen (`get_sequence_params`): `int` als Feld zwischen Minus und Plus, `float` als Slider mit
Feld zum Eintippen (Bereich aus dem Default: 0 bis eine runde Zahl ab dem Doppelten,
negativ symmetrisch; ein eingetippter Wert außerhalb weitet ihn), Haken für `bool`,
Textfeld für `str`, Listen (`list`, flaches `ndarray`) als ein Feld je Eintrag (ganze
Zahlen, wenn der Default nur ganze hat; ohne Default Zahlen mit Kommas). Typ `unknown` mit Default (kein einfacher Wert) und
verschachtelte Listen bleiben beim Default. Werte, die vom Default abweichen, stehen in
`sequence.params` und haben einen Knopf zum Zurücksetzen; die KI setzt sie mit
`patch_state` (`{"sequence": {"params": {"TE": 0.01}}}`, `null` setzt zurück). Der Server
prüft Namen und Typen gegen `get_sequence_params`; eine andere Sequenz beginnt bei ihren
Defaults. Gewählt wird im Sequenz-Browser. Mit Session ist es die Sequenz der Session;
ohne gibt die KI die Sequenz wie bei `select_sequence` an (`source`, `name`, `func`, optional
`pinned`, oder `sha256`).

**FoE berechnen** (Knopf oben rechts im Protokoll, Tool `compute_fov`, `foe.py`): baut die
Sequenz mit ihren Parametern (`seq_build`, wie der erste Schritt eines Dry-Runs, vom
Gateway gecacht; eine `.seq` so, wie sie ist) und gibt sie an `rapisim_analyze_rf_foe`,
**ohne** `transform`: das Volumen, das ihre HF-Pulse anregen, an der untransformierten
Sequenz. Dessen `total_foe` (Box mit Mitte, Achsen, halben Ausdehnungen in m) wird das
FOV, so wie es zurückkommt: die Achsen jeweils auf die nächste Weltachse gelegt (eine
unrotierte Sequenz gibt ein unrotiertes FOV), die Drehung als `rotation_deg`. Wo kein
Puls begrenzt (die Ebene einer Schicht), reicht die Box über die ganze roi der Analyse
(2 m); nichts wird geklemmt. Deshalb darf ein FOV bis 4000 mm groß sein (`MAX_SIZE_MM`).
Mit Session setzt das Tool das FOV als eigene Änderung, ohne gibt es es nur zurück; der
Knopf rechnet ohne Session und setzt es über die `Selection`.

Ein **Protokoll-Skript** (`export_protocol`, `protocol.py`) ist eine Sequenz mit ihren
Parametern als eigenständige `.py` im Format von v3: PEP-723-Block (`uv run prot_x.py`
schreibt `prot_x.seq`), Installations-Guard für Colab/Jupyter, `_anyfield_json` (Sequenz,
Parameter und, mit Session, Phantom, Gewebe, FOV, Matrix und Scanner-Konfiguration ohne
Token), der Code der Sequenz (eingebettet ohne eigenen Kopf und `__main__`; bei einer
Modul-Quelle importiert) und `def prot_<name>()` mit den gewählten Werten als Defaults.
Ein ganzes Notebook liest seine Parameter nach der `parameters`-Zelle aus
`__mrx_params__`. anyfield schreibt es selbst aus `seq_get_code` und `seq_describe`
(Python, Abhängigkeiten); tool-pulseqlib hat `export_protocol` nicht mehr. Es landet in den
eigenen Dateien (tmp) und lässt sich wie ein Upload per `sha256` wählen. Jede Messung
bekommt so ihr Protokoll-Skript (Rolle `protocol`); misslingt es, läuft sie mit einer
Warnung trotzdem.

Quellen, Dateien und Parameter kommen von den Sequenz-Tools des Gateways
(`seq_get_default_sources`, `seq_list_sources` mit dem Hash der `sources.toml`,
`seq_list_sequences`, `seq_describe` und `seq_get_code` mit einem Quellobjekt; `seq_build`
nur für Messungen und `compute_fov`), gecacht 10 Minuten (`sequences.py`). Den Text einer `sources.toml`
liest anyfield über `<gateway>/files/<sha256>`. Nichts davon führt Code aus, das Gateway
liest den Quelltext. `list_sequences` liefert die Quelle gepinnt (ein GitHub-Ref als
Commit, ein Paket mit Version), und so steht sie in `sequence.pinned`: dieselbe Wahl meint
denselben Code. Die Tools nehmen eine Quelle beim Namen (nachgeschlagen in der
`sources.toml` der Session, eines Hashes `sources` oder den Standard-Quellen) oder direkt als
`pinned`. Der Server prüft eine neu gewählte Sequenz gegen ihre gepinnte Quelle (die Datei
und Funktion gibt es, die Quelle ist gepinnt). `select_sequence` nimmt ohne `func` die
einzige Funktion einer Datei; eine Datei, die das Gateway nicht lesen kann, steht mit
`error` in der Liste und ist nicht wählbar. Eine Messung gibt der Pipeline `measure` die
Sequenz wie `seq_build` sie nimmt (`source`, bei `folder`/`module` `file`, `func`,
`params`; eine CAS-`.py`/`.ipynb` als Quelle vom Typ `cas`, eine CAS-`.seq` als `sha256`).

**Messen** (`measurements.py`, Konfigurationen in `scanner.py`, Tools in
`measure_tools.py`): `scanner.config` ist die aktive Konfiguration (`name`, `mode` und
Einstellungen), `scanner.configs` die gespeicherten (Name → Einstellungen; Standard
„Dry-Run“ und „Simulation“, aktiv „Simulation“). Ausgewählt ist ein Eintrag, wenn
`configs[config.name]` dieselben Einstellungen hat wie `config` (`scanner.selected`),
sonst ist `config` eine ungespeicherte Änderung. `mode`: `dry_run` (Sequenz bauen),
`simulate` (rapisim, Rekonstruktion), `mrzero` und `seq_check`
(vorgesehen, nicht ausführbar), `measure` (am Scanner: `token` ist der Scanner-Token des
Gateways, `scanner` nur ein angezeigter Name). `run_measurement` ruft die Pipeline
`measure` des Gateways mit Phantom, Geweben, FOV, Matrix und Sequenz des Zustands
(`scanner.measure_args`; eine CAS-`.seq` lässt sich noch nicht messen, das Gateway misst
nur, was es selbst baut). Mit `session_key` steht die Messung in
`measurements` (`id`, `mode`, `config`, `status` running/done/failed/cancelled,
`started_at`, `ended_at`, `node`: der gemessene Zustand im Verlauf, er ist das
Protokoll; `files`: Ergebnisse im CAS nach Rolle `seq`, `phantom`, `signal`,
`reco_npy`, `reco_magnitude`, `reco_phase` und `protocol`, das Protokoll-Skript, siehe oben; `warnings`; `error`;
`pending`: Rollen, die noch kommen, `["protocol"]` solange das Protokoll-Skript fehlt). Geschrieben wird
jeweils als eigener Knoten (nie zusammengefasst): beim Start (`running`), beim Ende und,
falls das Protokoll-Skript erst nach dem Ende fertig wird, noch einmal dafür. Dazwischen
pollt die UI `get_measurement` bzw. `list_measurements` (alle paar Sekunden), ohne dass
etwas geschrieben wird; der Poll, der das Ende (bzw. das Protokoll) sieht, schreibt es,
aber nur, wenn die Messung im aktuellen Zustand der Session noch offen ist (`running`
oder `pending`; nach einem Undo vor ihren Start nicht; ein Redo dorthin holt es beim
nächsten Poll nach). Die Dateien eines solchen Schreibens hängt anyfield im Hintergrund
ans Projekt (`link_later`): das Ende erscheint sofort, die Dateien liegen ohnehin einen
Tag im `tmp` des Nutzers, und ein fehlgeschlagener Link holt der nächste Abgleich nach.

**Dry-Run und Simulation** laufen als Job (`runner.py`): `run_measurement` macht keinen
Gateway-Aufruf, legt die Messung an (`running`, `progress` `preparing`) und antwortet
sofort. Der Job liest die Parameter der Sequenz für ihr Raster (`seq_describe`, aus dem
Cache, wenn möglich), ruft die Pipeline `measure` und baut daneben das Protokoll-Skript
(`seq_get_code`, `files_upload`). Er berichtet in einen eigenen Eintrag `mp:<id>`
(nur er schreibt ihn): die Stufe (`preparing`, `building`, `simulating`,
`reconstructing`, aus den Progress-Meldungen des Gateways), Warnungen, das Ergebnis der
Pipeline, sobald es da ist, und das Protokoll-Skript. Der Poll liest ihn: die Stufe
kommt als `progress`, das Ergebnis beendet die Messung, auch wenn das Protokoll noch
fehlt. Ohne Session gibt es nur den
Datensatz; `run_measurement` nimmt dann `state` (wie `get_state`), und
`list_measurements` zeigt die Messungen der App-Instanz (`_meta` `anyfield/instance`).
Ergebnisse kommen zusätzlich als Resource-Links (CAS-URLs des Gateways) in den Chat.

**Am Scanner** (`measure`): `run_measurement` ruft `measure` mit `mode: "measure"` und dem
Token als Gateway-Argument `scanner` im Aufruf selbst (der Token geht an keinen Job),
das Protokoll-Skript entsteht parallel dazu; `measure` baut die Sequenz und reiht einen
Scan-Job ein (Start: `running` mit `job` und `seq`). Kein Hintergrund-Job: der
Poll (`get_measurement`, `list_measurements`) fragt das Gateway selbst (`measure_result`
mit `wait: 0`, FOV und Matrix aus dem Datensatz), je Messung höchstens alle 2,5 s
(`POLL_S`, Zeitstempel im Datensatz). Den Zwischenstand (queued, measuring, …) liefern
die Polls als `progress` (`{status, message}`, bei `list_measurements` nach Messungs-ID),
er kommt nicht in den Zustand. `done` bringt `signal`, `kspace`, `reco_*`; `cancelled`
endet als `cancelled`, `failed` und `expired` als `failed`; 10 Fehler in Folge beim
Nachfragen (unbekannter Job) ebenso. `cancel_measurement` ruft `scan_cancel`. Der Token
steht nur in der Konfiguration: im Log (auch als Gateway-Argument) und in Fehlertexten
maskiert, nie im Datensatz, in der Messung oder im Protokoll.

`apply_measurement_protocol` übernimmt das Protokoll einer Messung: Phantom, Gewebe,
FOV, Matrix, Sequenz (mit Parametern) und die Konfiguration, mit der sie lief, als
`<Konfiguration>@<Sequenz>` (ungespeichert), als **neue Änderung** auf den aktuellen
Zustand (kein `goto_state`; Messungen, Layout und gespeicherte Konfigurationen bleiben).
Mit Session kommt das Protokoll aus dem Knoten `node`; ohne aus dem Datensatz der
Messung (dort ohne Scanner-Token), und der Aufrufer setzt es selbst in seinen Zustand.

Die **Scanner-Konfiguration** (`scanner_config`, `open_scanner_config`) zeigt zuerst, fest,
die aktive Konfiguration mit ihrem Formular (Name, Modus, bei `measure` Scanner und Token
als Passwortfeld; `mrzero` und `seq_check` ausgegraut), darunter die gespeicherten: ein Klick
macht eine zur aktiven, der Mülleimer löscht sie (nach Rückfrage), „+“ legt eine neue an.
Gespeichert wird immer unter dem Namen im Feld; gibt es ihn schon (mit anderen
Einstellungen), warnt ein Ausrufezeichen, dass Speichern ihn überschreibt. Umbenennen:
unter dem neuen Namen speichern, den alten löschen. „Speichern“ ist nur aktiv, wenn die
aktive Konfiguration nicht schon gespeichert ist. Der **Scanner** (`scanner`,
`open_scanner`) startet eine Messung mit der aktiven Konfiguration (Dropdown: die
gespeicherten; Zahnrad: Scanner-Konfiguration über `openTool`) und listet die Messungen,
neueste zuerst, mit Icon des Modus und Status. Eine gestartete Messung steht sofort oben
in der Liste (eigene Zeile, „startet“), bis die echte Zeile da ist; neben dem Status steht,
wo sie gerade ist (Sequenz vorbereiten, bauen, simulieren, rekonstruieren; am Scanner der
Stand des Scan-Jobs). Solange eine läuft oder ihr Protokoll-Skript noch fehlt (dort ein
Spinner statt `.py`), pollt er alle 2 s `list_measurements` (über `activity.poll`). Je Messung: Abbrechen (laufend), „Protokoll
übernehmen“ (`apply_measurement_protocol`), Sequenzansicht (kommt später) und die Downloads
`.seq`, `.py` (Protokoll-Skript) und `.nii.gz` (was da ist). „Bild anzeigen“ setzt die Magnitude-Rekonstruktion
vorn in die Liste der geöffneten NIfTIs (`niftis`) und holt einen NIfTI-Viewer nach vorn
(`RECO_TOOL` in `src/lib/measure.ts`, über `openTool`): im Workspace einen vorhandenen,
nur ohne einen neuen; in einer einzelnen MCP App als Bitte in den Chat. Wird eine Messung
fertig, die der Scanner laufen sah, geschieht das von selbst (nicht in einer MCP App). Ohne Session zeigt er die Messungen der App und schreibt sie in den Kontext
des Chats; `open_scanner` nimmt dann `state` wie `run_measurement`. Helfer (Auswahl,
Patches, Downloads): `src/lib/measure.ts`.

Jede Messung hat einen Datensatz `mr:<id>` im Modal Dict `anyfield-measurements` (alle
Container sehen ihn), ihr Job dort seinen Bericht `mp:<id>`. Die Simulation läuft im
Gateway synchron (Minuten); auf Modal nicht als Task im Web-Container: Polls landen bei
zustandslosem HTTP in irgendeinem Container, und ein Container ohne Requests wird nach
`scaledown_window` gestoppt, samt seinen Tasks. Stattdessen startet `run_measurement` die
Modal-Funktion `measure_job` (`runner.ModalRunner`, eigener Container, `timeout` 1 h) mit
dem Gateway-Token des Aufrufers; sie nutzt den Gateway-Cache (`anyfield-gateway-cache`)
für `seq_describe` und `seq_get_code`, und jeder Container fragt über die
`FunctionCall`-ID ab, ob sie vorbei ist. Der Testserver und die Tests nehmen einen
asyncio-Task (`runner.TaskRunner`).

Der **Workspace** (`workspace`, `open_workspace`) zeigt mehrere Tools in Panels
([dockview](https://dockview.dev)): als Reiter gestapelt, nebeneinander oder
untereinander. Der Nutzer zieht Reiter und Trennlinien, schließt Panels und fügt Tools
über das Menü „Tool hinzufügen“ hinzu (Icon und Name). Dateien, Scanner und Session
stehen jeweils in einem Untermenü, die übrigen Tools direkt in der Liste. Rechts in der Leiste öffnet ein
Nutzer-Knopf Home (`open_home`) als Dialog, daneben Abmelden nur als Icon. In der Mitte wählen zwei Menüs das Projekt
und die Session (die Session der zuletzt geänderten, wenn ein anderes Projekt gewählt wird).
Die Menüs sind grau (`bg-surface-200-800`), nicht in der gefüllten Vordergrundfarbe.
Die Anordnung gehört dem angemeldeten Nutzer und dieser Session
(`w:<user>:<session>`, `get_layout` / `set_layout`), nicht dem Session-Zustand: Undo,
Redo und `goto_state` verschieben keine Panels. `null` ist die Standard-Anordnung
(Phantom- und Sequenz-Browser links, visueller FOV-Planer, rechts FOV-Planer und Protokoll).
Die KI setzt sie mit `set_layout` oder übergibt sie an `open_workspace` (dann wird sie
gespeichert und der Workspace geöffnet), etwa um ein Ergebnis mit passenden Tools zu zeigen:

```json
"layout": { "root": { "split": "row", "sizes": [0.3, 0.7], "children": [
  { "tabs": [{ "id": "p1", "tool": "phantom_browser" }, { "id": "p2", "tool": "file_explorer", "options": { "mode": "sequence" } }], "active": 1 },
  { "split": "column", "children": [{ "tabs": [{ "id": "p3", "tool": "fov_viewer" }] }, { "tabs": [{ "id": "p4", "tool": "fov_planner" }] }] }
] } }
```

Ein Knoten ist ein Split (`split`: `row` nebeneinander, `column` untereinander;
`children`; `sizes` als Anteile) oder ein Stapel mit Reitern (`tabs`, `active`). Ein Panel
ist ein Tool (Name ohne `open_`) mit den Optionen seines `open_*`-Tools; alle Panels
hängen an derselben Auswahl. Der Server prüft Tools und Optionen, vergibt fehlende `id`s,
normiert `sizes` und fasst einen Split in einem Split derselben Richtung zusammen
(`layout.py`). `{"root": null}` ist ein leerer Workspace, `null` die Standard-Anordnung.
Ohne Session ist ein mitgegebenes Layout nur die
Startansicht (sie kommt neben dem Zustand zurück) und wird nicht gespeichert; die MCP App
hält das aktuelle Layout dann selbst (`McpApp`, auch über einen Sprachwechsel) und gibt es
dem Chat im Kontext mit. Mit Session gehört es zum Nutzer (`w:<user>:<session>`, Login
nötig) und wird mit der Session gelöscht. Zwei Leute
mit demselben Session-Link haben jeder ihre eigene Anordnung. Die Seite schickt das Layout,
wenn das Ziehen fertig ist, und fragt es regelmäßig neu ab; ein anderswo geändertes Layout
baut die Panels neu auf. Schmal (Handy) zeigt der Workspace die Panels als Reiter, ohne das
Layout zu ändern. Im Chat bietet er Vollbild an, wo der Host es kann. Die Workspace-App
enthält alle Tools und ist die größte App (etwa 1,2 MB gzip); die einzelnen Apps importieren
nur ihr Tool.

Ein Tool öffnet ein anderes über `Transport.openTool(tool, options)` (bzw.
`client.openTool`): Im Workspace (Website, Workspace-App) kommt ein Panel dieses Tools
mit denselben Optionen nach vorn, sonst wird es als Reiter im aktiven Bereich eingefügt.
Eine einzelne MCP App ohne Workspace bittet stattdessen die KI im Chat darum („Open the
<tool> tool: call open_<tool> with {…}“, mit dem Session-Key).

Der **NIfTI-Viewer** (`nifti_viewer`, `open_nifti_viewer`, bis Schema 3 „Phantom-Vorschau“
`phantom_preview`) ist derselbe Viewer wie der visuelle FOV-Planer, ohne FOV-Box und mit
einer Auswahl statt des festen Phantoms: Rechts neben der Ansicht (und der Eigenschaft)
steht ein Dropdown mit dem, was der NIfTI-Viewer gezeigt hat (Zustandsfeld `niftis`,
neueste zuerst, jede URL einmal, höchstens 20; `url: null` ist das Phantom der Session,
es steht nur drin, wenn ein NIfTI-Viewer es gezeigt hat). Was ein Viewer zeigt (gewählt
oder als Erstes), rückt nach vorn; jeder Viewer folgt dem vordersten, ein anderswo
geöffnetes NIfTI (fertige Messung, „Bild anzeigen“, die KI mit
`open_nifti_viewer(url=…)`) erscheint also in den offenen Viewern. Was ein Viewer zeigt,
ist pro Viewer und nicht im Zustand. Zu Beginn zeigt er, was seine Optionen sagen
(`NiftiViewerOptions` in `layout.py`):

- ohne Optionen den vordersten Eintrag, bei leerer Liste das Phantom der Session (Gewebe im
  Browser zusammengestellt, mit Auswahl der Eigenschaft);
- `grid: "fov"`: das Phantom auf dem geplanten Scan-Raster (`fov`, `matrix`, vom Gateway
  resliced; so im FOV-Planer);
- `url` (und `title`): ein beliebiges NIfTI, z. B. eine Rekonstruktion im CAS,
  `<gateway>/files/<hash>`. Panel im Workspace:
  `{"tool": "nifti_viewer", "options": {"url": "https://mcp.anyfield.net/files/<hash>", "title": "reco-nufft-magnitude.nii.gz"}}`,
  im Chat `open_nifti_viewer(url=…, title=…)` mit oder ohne Session. Endet `title` auf
  `.nii`/`.nii.gz`, sagt er NiiVue das Format (sonst gilt `.nii.gz`).

Ohne Session ist `open_nifti_viewer` ein schneller Blick auf ein beliebiges Phantom: Die
KI gibt `collection` und `name` (oder `sha256`) an, optional `property` und `tissues` zum
Start, oder eine `url`. Mit Session zeigt es Phantom und Ansicht der Session; `collection`,
`name`, `sha256`, `property`, `tissues` entfallen. Im Test-Host werden weitere
Query-Parameter zu Tool-Argumenten, z. B.
`/dev/app-host.html?tool=open_nifti_viewer&collection=endres-brainweb-002&name=subj04-3T-1mm.json&property=T1`.

anyfield hält keine Phantomdaten. Katalog und Karten liefern die bifti-Tools des
MRX-Gateways (`bifti_list_collections`, `bifti_list_phantoms`,
`bifti_get_property_maps`). Gateway-Aufrufe laufen mit Login als der Nutzer (Token
Exchange bei AuthKit). Die Karten (PD, T1, T2, T2′, ADC, dB0,
B1±; über die Gewebe kombiniert) sind NIfTIs unter `<gateway>/files/<hash>`, die Browser
und MCP Apps ohne Login laden. Mit `fov` und `matrix` liefert `get_phantom_maps` die
Karten auf dem geplanten Scan-Raster (Reslicing); das FOV wird dafür aus dem
Scanner-Rahmen der Karten in den RAS+-Rahmen des Phantoms zurückgedreht. Der NIfTI-Viewer
mit `grid: "fov"` zeigt das Phantom so.

`get_phantom_zip` liefert das Phantom selbst als bifti-`.zip` mit allen Geweben, auf
seinem `reslice_to`-Raster, falls es eines hat (`bifti_get_phantom` mit `reslice: true`,
das Gateway resliced), sonst so, wie es in der Registry oder im CAS liegt (BrainWeb 1 mm:
etwa 31 MB, entpackt etwa 200 MB). Über 8 Mio. Voxel (`max_voxels`, wie der Default von `bifti_get_property_maps`) vergröbert das Gateway um einen ganzzahligen Faktor: BrainWeb 1 mm (7,1 Mio.) kommt ganz, 0,5 mm vergröbert; `coarsening` in der Antwort, die Viewer zeigen ihn unter dem Histogramm an. Der Browser lädt es und stellt die Gewebe selbst zusammen: Ein Web Worker
(`src/lib/volume/`, einer je Seite, mit [`@mrx-org/bifti`](https://github.com/mrx-org/bifti-phantoms/tree/main/typescript),
`loadPhantomFromZip`) rechnet für die gewählten Gewebe (`tissues`) und die Eigenschaft
(`view.property`) die Karte wie `bifti_get_property_maps`: PD als Summe der Dichten,
die anderen dichtegewichtet (Σρᵢpᵢ / Σρᵢ, unendlich zählt 0), B1± als Betrag des
Kanalmittels; im NIfTI-Kopf als Fenster das 2./98. Perzentil, wo Gewebe ist (der Viewer
nimmt sein eigenes, siehe oben). Das Ergebnis geht als NIfTI im
Speicher (Scanner-Rahmen, wie die Karten) an den Viewer. Ein Gewebe-Klick braucht so
keinen Gateway-Aufruf. Wo kein Worker startet (Sandbox), rechnet die Seite selbst.
NIfTI-Viewer und visueller FOV-Planer nutzen das. Auf dem geplanten Scan-Raster
(`grid: "fov"`) resliced weiter das Gateway (`get_phantom_maps` mit `fov`).

Den bifti-Leser liefert das npm-Paket `@mrx-org/bifti` (Quelle: `typescript/` in
bifti-phantoms).

FOV-Planung sind zwei Tools: der **FOV-Planer** (`fov_planner`) mit Slidern für Position,
Rotation, Größe und Matrix (eine Affine mit Raster) und der **visuelle
FOV-Planer** (`fov_viewer`, `open_fov_viewer`), das Phantom mit der FOV-Box, breit im
2×2-Raster oder einer Ebene. Beide nutzen denselben Viewer-Baustein wie der NIfTI-Viewer:
den Viewer-Kern `VolumeViewer` (NiiVue, ein Volumen aus einer URL oder im Speicher,
Ansicht, Histogramm mit Fensterung, FOV-Box). Über dem Bild wählt ein Dropdown die
Ansicht: 2×2 (Standard) oder eine Ebene. Unter 480 px Breite ist 2×2 darin gesperrt und
eine Ebene zu sehen (wird es wieder breit, kommt 2×2 zurück). Als Panel füllt die Ansicht
die Höhe, NiiVue passt das Bild ein (kein Scrollen). NiiVue hält Drag-Events auf seinem
Canvas an; damit ein Tab auch über dem Bild auf die Ablagezonen des Workspace fällt, lässt
der Canvas den Zeiger durch, solange gezogen wird.

Im visuellen Planer wird die Box in den 2D-Ansichten mit der Maus bearbeitet (Strg oder
Cmd): ziehen verschiebt die Box mit der Maus in der Ebene der Ansicht (sie bleibt dort
gepackt, wo man klickt), Rechtsklick ziehen dreht um die
Normale der Ansicht (Shift: fein), Mausrad ändert die Größe der Box-Achse entlang der
Vertikalen der Ansicht (etwa 2 mm je Raste, Shift: fein). Ohne Strg bleibt die Maus bei NiiVue
(Fadenkreuz, Schichten, Rechtsklick ziehen: Fensterung). Auf Touch-Geräten schaltet ein
Knopf über der Ansicht die Finger auf die Box um: ein Finger verschiebt, zwei Finger drehen
(ab 5°, damit Spreizen nicht mitdreht). Spreizen ändert die Box-Achse, in deren Richtung
gespreizt wird, um so viel, wie die Finger entlang dieser Achse auseinandergehen (diagonal:
beide; je Achse ab 3 mm). Die Achsen drehen dabei mit der Box mit, Drehen und Spreizen
gehen also gleichzeitig.

Der **Zustands-Editor** (`state`, `open_state`, nur mit Session-Key) zeigt den Zustand
als JSON zum Bearbeiten (CodeMirror, Syntaxfehler im Text markiert). „Update“ schickt,
was sich gegenüber dem geladenen Stand geändert hat, als Merge Patch an `patch_state`, mit
`expected_rev` (gelöschte Felder: zurück auf ihren Standard). Prüft der Server die
Änderung nicht durch oder hat sich die Session inzwischen geändert, steht seine Meldung im
Editor und der Text bleibt. „Reload“ verwirft die Änderungen und lädt den aktuellen
Zustand; hat sich die Session seit dem Laden geändert, zeigt er ein Warn-Icon.
„Auto-reload“ zeigt immer den aktuellen Stand, schreibgeschützt; „Update“ und „Reload“
sind dann aus (pro Ansicht, nicht im Zustand). Im Workspace ist er ein Panel.

Das **Wiki** (`wiki`, `open_wiki`, Workspace-Panel) zeigt die Wissensbasis des Gateways
(`knowledge_list`, `knowledge_read`, `knowledge_graph`), nur zum Lesen. Eine KI liest sie
direkt über die Gateway-Tools (mit Suche); `list_wiki`, `read_wiki` und `get_wiki_graph`
sind für die UI. Oben ein Segmented Control mit drei Ansichten, daneben Zurück und Vor
durch das Gelesene:

- **Dateien**: Baum mit Filter nach Titel oder Pfad.
- **Lesen**: die Notiz, darüber eine Zeile mit Pfad, Status und Zahl der Links und
  Backlinks. Sie ist zugeklappt; aufgeklappt zeigt sie die Eigenschaften des
  YAML-Headers, Links und Backlinks zum Anklicken. Ohne gewählte Notiz öffnet `AGENTS.md`.
- **Graph**: alle Notizen und ihre Links (`force-graph`), Farbe nach Top-Ordner, Bilder
  auf Wunsch. Zeigen auf eine Notiz hebt ihre Nachbarn hervor.

Ein Klick im Baum, im Graph oder auf einen Link öffnet die Datei in „Lesen“. Option `path`:
Notiz zum Start, auch mit Überschrift (`Sequences/TSE.md#Code`). Was offen ist, steht nicht
im Zustand; ohne Session erfährt der Chat, welche Notiz der Nutzer liest.

Die **Datei-Tools** zeigen die Dateien des Nutzers im Speicher (CAS) des Gateways.
anyfield hält keine Dateien, die Bytes gehen direkt zwischen Browser und Gateway. Ein
Tool, der **File Explorer** (`file_explorer`, `open_file_explorer`, Workspace-Panel):

- Oben zentriert ein Segmented Control mit den Bereichen `tmp`, `projects`, `my_files`
  (je ein Top-Ordner beim Gateway, `files_list`, siehe unten) und der Suche, daneben
  Aktualisieren. Darunter der Pfad des offenen Ordners (mit „Neuer Ordner“ in
  `my_files`: ein Eingabefeld als letztes Glied, Enter öffnet den neuen Ordner) oder das
  Suchfeld mit dem Filter (alle Dateien, nur BIfTIs `.zip`, nur Sequenzen `.seq`, `.py`,
  `.ipynb`). Unten ein kurzer Hinweis zum Bereich. Start: `tmp` (Option `folder`).
- Die Suche fragt das Gateway nach Name oder Pfad in allen Ordnern (`list_user_files`
  mit `recursive` und `query`, sobald das Tippen pausiert); vor jedem Treffer das Symbol
  seines Bereichs. `list_user_files` gibt Seiten zurück (`next_cursor`), die Liste lädt alle.
- Tabelle nach jeder Spalte sortierbar, schmal horizontal scrollbar. Die Liste kommt sofort
  aus dem Cache des Browsers; eine Aktion erscheint sofort, danach lädt die Liste im
  Hintergrund neu (Aktualisieren dreht sich).
- Klick auf eine Zeile: ein Ordner öffnet sich; mit Session im Modus `bifti` wird die
  Datei Phantom der Session, im Modus `sequence` ihre Sequenz; im Chat ohne Session wird
  die Datei markiert und das Modell erfährt es über den Modell-Kontext (keine Nachricht,
  die würde der Host als Warnung zeigen); sonst öffnet sich ein NIfTI im NIfTI-Viewer,
  andere Dateien melden, dass sie sich nicht öffnen lassen.
- Hochladen: Knopf links vom Segmented Control oder Dateien irgendwo auf den Explorer
  ziehen. Ziel ist der offene Ordner in `my_files`, sonst `tmp`. Der Browser holt je Datei
  eine kurzlebige Upload-URL (`create_file_upload_url`, beim Gateway `files_upload_url`)
  und lädt per POST dorthin hoch (CORS des Gateways erlaubt kein PUT); das Gateway legt
  jeden Upload in `tmp` ab, nach `my_files` wird er danach verschoben. Je Datei ein
  Hinweis mit Ziel und Fortschritt in Prozent, am Ende Erfolg oder Fehler. Im Chat erfährt
  das Modell Name und Hash (Modell-Kontext).
- Kontextmenü je Zeile (`edit_user_files`), soweit der Ordner es erlaubt: Hash kopieren,
  Umbenennen, Behalten (nach `my_files`), Nach `my_files` kopieren (aus `projects`),
  Verschieben, Herunterladen (`<gateway>/files/<hash>`, ohne Login: der Hash ist die
  Berechtigung; im Chat über `openLink`), Löschen. Löschen fragt nicht: in `my_files`
  wandert die Datei nach `tmp` (Papierkorb, einen Tag später weg), in `tmp` ist sie weg.
- Optionen: `mode` (`all`, `bifti`, `sequence`) legt den Filter fest, auch für die Ordner,
  ohne Dropdown (`bifti`: ohne Spalte „Typ“); `download=false` ohne Download. Phantom- und
  Sequenz-Browser zeigen ihn fest im Modus ihrer Dateien, ohne Aktionen (`select`).

Ordner beim Gateway (`mcp-gateway`, `docs/files.md`): `tmp` (Uploads und Tool-Ergebnisse,
weg einen Tag nach der letzten Nutzung), `my_files` (gehört dem Nutzer) und
`projects/<id>` (gehört anyfield). Die Daten liegen einmal im CAS, jeder Ordner verweist nur
darauf; gelöscht wird eine Datei erst, wenn kein Ordner sie mehr hält.

**Projekt-Ordner** (`project_files.py`): anyfield hält in `projects/<id>` jede Datei, die
ein Zustand des Projekts nennt (jeder `sha256`-Wert und jede `<gateway>/files/<hash>`-URL
im Zustand, mit Namen). `Projects.change` meldet die neuen Hashes vor dem Speichern
(`files_link_project`), Anlegen und Umbenennen setzen den Namen des Ordners, Löschen gibt
die Dateien nach `tmp` zurück (`files_remove_project`). Beim ersten Zugriff auf ein Projekt
je Container gleicht anyfield den Ordner im Hintergrund mit allen Zuständen ab (auch für
Projekte von vor den Ordnern). Ein Fehler des Gateways hält keine Änderung auf; was das CAS
nicht mehr hat, bleibt draußen. Mitarbeiter einer geteilten Session verlinken in ihre
eigenen Projekt-Ordner.

## Aufbau

```
backend/   Python (uv), FastMCP, Modal
  src/anyfield/server.py     Tools, Routen
  src/anyfield/auth.py       Login (AuthKit) nur für Session-Verwaltung
  src/anyfield/gateway.py    Gateway-Tools im Namen des Nutzers (Token Exchange; eine MCP-Verbindung je Token, wiederverwendet)
  src/anyfield/store.py      Modal Dict + Volume (Dict-Einträge verfallen nach 7 Tagen)
  src/anyfield/migrations.py Migrationen gespeicherter Sessions (Schema-Versionen)
  src/anyfield/projects.py   Projekte, Sessions, Schreibpfad mit Verlauf (Undo, Redo, Abzweigen)
  src/anyfield/project_tools.py  Projekt- und Session-Tools (dünn, Logik in projects.py)
  src/anyfield/history.py    Hash, geänderte Schlüssel, Zusammenfassen, Baum für get_history (rein)
  src/anyfield/history_tools.py  Verlaufs-Tools (get_history, undo, redo, goto_state, open_history)
  src/anyfield/calllog.py    Log der Aufrufe: Middleware, Speicher (Chunks), Lesen mit Cursor
  src/anyfield/log_tools.py  Log-Tools (lesen, Ereignis, Log Viewer)
  src/anyfield/cache.py      Cache der Gateway-Antworten (letzte bekannte im Modal Dict), `_meta` Frische
  src/anyfield/status.py     Zustand des Gateways (`get_server_status`), Aufwecken
  src/anyfield/phantoms.py   Katalog und Karten vom Gateway, FOV → Scan-Raster
  src/anyfield/phantom_tools.py  Phantom-Tool
  src/anyfield/sequences.py  Sequenz-Quellen, Dateien und Parameter vom Gateway
  src/anyfield/seq_tools.py  Sequenz-Tool
  src/anyfield/scanner.py    Scanner-Konfigurationen, Argumente der Pipeline `measure`, Maskieren
  src/anyfield/measurements.py  Messungen: Start, Poll, Ende in den Zustand
  src/anyfield/runner.py     Der Job einer Messung und wo er läuft (Modal-Funktion, lokal Task)
  src/anyfield/measure_tools.py  Mess-Tools (dünn)
  src/anyfield/layout.py     Workspace-Layout: Prüfung und Normierung
  src/anyfield/views.py      Form der Tool-Ergebnisse, die das Frontend liest (für die Typen)
  src/anyfield/schema.py     JSON-Schema der Modelle für `pnpm gen`
  src/anyfield/file_tools.py     Datei-Tools (Upload, Liste, Ordner, Download über das Gateway)
  src/anyfield/wiki_tools.py Wiki-Tools (Wissensbasis des Gateways, mit Cache)
  src/anyfield/agent.py      KI-Chat: Proxy zu Cursors Cloud Agents (`/agent/...`)
  src/anyfield/modal_app.py  Deployment
frontend/  Svelte 5, TypeScript, Vite, NiiVue, Skeleton (UI), Lucide (Icons)
  src/lib/generated/         Erzeugt (`pnpm gen`): TypeScript-Typen der Backend-Modelle
  src/lib/client/            Transport: MCP-HTTP (Web), MCP App, Mock; Browser-Cache (cache.ts)
  src/lib/state/             Selection: SessionStore (Polling, optimistisch) oder LocalSelection;
                             Resource (Cache + Neuladen), ServerStatus
  src/lib/components/fov/    FOV-Planer (Slider) und visueller FOV-Planer
  src/lib/components/phantom/  Phantom-Browser
  src/lib/components/viewer/   NIfTI-Viewer, Viewer-Kern VolumeViewer (NiiVue), Histogramm, Auswahl der Eigenschaft
  src/lib/volume/            Gewebe zusammenstellen (Web Worker, @mrx-org/bifti), NIfTI im Speicher
  src/lib/components/session/  Zustands-Editor (JSON, Tool `state`)
  src/lib/components/history/  History-Tool (Graph aus src/lib/history.ts)
  src/lib/components/log/    Log Viewer (Helfer in src/lib/log.ts, Ereignisse aus src/lib/events.ts)
  src/lib/components/files/    File Explorer
  src/lib/components/wiki/     Wiki: Dateibaum, Lesen, Graph (Helfer in src/lib/wiki*.ts)
  src/lib/components/chat/     KI-Chat (Client, SSE, Verlauf in src/lib/agent.ts)
  src/lib/components/sequence/ Sequenz-Browser
  src/lib/components/scanner/  Scanner und Scanner-Konfiguration (Helfer in src/lib/measure.ts)
  src/lib/components/workspace/ Workspace (dockview), Verzeichnis der Tools in src/lib/tools.ts,
                             Layout ↔ dockview in src/lib/layout.ts
  src/web/                   Web-App
  src/mcp-app/               MCP Apps: je ein Einstieg <name>.ts, gemeinsame Hülle McpApp.svelte;
                             gebaut aus der Vorlage mcp-app.html zu dist/<name>-app.html
                             (scripts/build-apps.mjs, alle Einstiege)
  dev/app-host.html          Test-Host für die MCP App
```

## Typen aus dem Backend

Die TypeScript-Typen des Session-Zustands und der Tool-Ergebnisse, die das Frontend
liest (Session, Projekt mit Sessions, Verlauf, FOV-Änderung), kommen aus den
Pydantic-Modellen des Backends (`models.py`, `views.py`). Nach einer Änderung dieser
Modelle in `frontend/`:

```sh
pnpm gen
```

Das ruft `uv run python -m anyfield.schema` im Backend auf (JSON-Schema im Modus
„serialization“: so, wie die Tools es liefern; jedes Feld des Zustands ist da) und
schreibt mit `json-schema-to-typescript` `src/lib/generated/backend.ts`. Die Datei
wird eingecheckt und nie von Hand geändert; CI prüft, dass sie aktuell ist.
`src/lib/types.ts` benennt die Typen so, wie das Frontend sie nutzt (z. B.
`CatalogPhantom`, `Session`), lockert, was das Frontend selbst baut (`func` und
`params` einer gewählten Sequenz, das Workspace-Layout), und enthält den Rest
(Daten vom Gateway, Log). Die Tools bauen ihre Ergebnisse weiter als Dicts;
`tests/test_views.py` prüft sie gegen `views.py`.

## Cache und Serverstatus

anyfield und das Gateway laufen auf Modal und stoppen im Leerlauf; der nächste Aufruf
wartet dann auf einen Container. Damit die UI trotzdem sofort zeigt, was sie schon kennt,
gibt es zwei Caches für Daten des Gateways:

- **Browser** (`src/lib/client/cache.ts`, `src/lib/state/resource.svelte.ts`): Kataloge
  (Sequenz-Quellen und ihre Dateien, Phantom-Sammlungen und ihre Phantome), die eigenen
  Dateien und an Commit oder Hash gebundene Daten (Parameter, Quelltext, Gewebe) liegen
  in `localStorage` und erscheinen sofort. Neu geladen wird im Hintergrund, wenn nichts
  da ist, wenn die Daten zu alt sind (Kataloge 1 Tag, Dateien 5 Minuten) oder auf Klick.
  Ein anderer `origin` einer Quelle ist ein anderer Eintrag. In MCP Apps auf claude.ai
  gilt der Speicher pro Chat (eigene Origin je Chat): ein neuer Chat beginnt leer.
- **Server** (`backend/src/anyfield/cache.py`): die letzte Antwort des Gateways auf
  Katalog-Aufrufe bleibt im Modal Dict `anyfield-gateway-cache`. Ist sie älter als
  10 Minuten und braucht das Gateway länger als 1,5 s, antwortet anyfield mit ihr und
  holt die neue im Hintergrund. Das hilft auch einem neuen Chat und der KI.

Frische geht über `_meta`, die Tools selbst bleiben gleich: ein Ergebnis aus dem Cache
trägt `anyfield/freshness` (`fetched_at`, `stale`), ein Aufruf mit `anyfield/refresh`
geht am Server-Cache vorbei. Nach einer `stale` Antwort fragt der Client sofort mit
`refresh` nach. Der Knopf „Aktualisieren“ (`RefreshButton`) in Sequenz-Browser
(Icon neben **Quellen** für Quellen und offene Dateien, beschriftet je Quelle für deren
Dateien), Phantom-Browser und Dateiliste zeigt das: grau und drehend, solange geladen wird,
im Tooltip der Stand; ein Klick lädt am Cache vorbei.

Hängt ein Aufruf länger als 1,5 s, fragt der Client `get_server_status`: antwortet
anyfield nicht, startet anyfield selbst, sonst sagt die Antwort, ob das Gateway startet
(Container-Zahl von Modal, wartende Gateway-Aufrufe). Eine MCP-App zeigt dann „anyfield
startet …“ bzw. „Gateway startet …“ (`ServerStatus.svelte`). Jede Seite und App fragt
beim Öffnen einmal; das weckt ein schlafendes Gateway, bevor es gebraucht wird.

Jeder Poll (Session alle 500 ms, versteckt 5 s; History; Log) hält anyfield auf Modal
wach (`scaledown_window` 300 s). Darum pausiert jede Seite und jede MCP App nach fünf
Minuten ohne Eingabe (Zeiger, Tasten, Rad, Fokus, Tab wieder sichtbar): alle Polls halten
an, ein graues, verschwommenes Overlay mit Mond und „Pausiert“ liegt über allem
(`Paused.svelte`). Die nächste Eingabe weckt sie und fragt sofort nach. Eine Änderung von
anderen (z. B. der KI) zählt auch als Aktivität. Polls laufen deshalb über
`activity.poll` (`src/lib/state/activity.svelte.ts`), nie über ein eigenes `setInterval`.
In einer MCP App zählt nur, was im iframe passiert: Tippen im Chat weckt sie nicht.

## Sprachen

Die UI gibt es auf Englisch (Basis und Fallback), Deutsch, Spanisch, Französisch und
Italienisch, mit [Paraglide JS](https://paraglidejs.com): je Sprache eine Datei
`frontend/messages/<sprache>.json` (Schlüssel → Text, Platzhalter `{name}`), daraus macht
`pnpm i18n` (läuft vor `dev`, `check`, `test`, `build`) typisierte Funktionen in
`src/paraglide/` (generiert, nicht im Repo): `m.files_none()`. Zahlen und Datum über die
Helfer in `src/lib/i18n.svelte.ts` (`formatNumber`, `formatDateTime`, Intl). Nicht
übersetzt werden Tool-Namen (Rahmen, Panel-Reiter), Fehlermeldungen und alles, was an die KI
geht (Tool-Beschreibungen, „In den Chat“).

## Einstellungen

Pro Nutzer (Login) speichert der Server Sprache, Farbschema (eines der 24 Skeleton-Themes,
Standard `cerberus`), Hell/Dunkel (`light`, `dark`, `auto`) und `chat_theme`: ob MCP Apps
im Chat die Farben des Chats übernehmen, wo er welche schickt (sonst gilt das Farbschema,
mit eigenem Hintergrund). Sie gelten auf der Website und in jeder MCP App; die KI ändert
sie mit `set_user_settings` (z. B. auf die Sprache des Gesprächs), `get_user_settings`
liest sie. Die Website hält die Einstellungen zusätzlich im Browser (`localStorage`):
so gelten sie schon auf der Login-Seite, die des Nutzers kommen nach der Anmeldung dazu. Nicht gesetzt (`null`): Sprache des Chats bzw.
Browsers, sonst Englisch; Hell/Dunkel des Chats bzw. Systems; Chat-Farben an. Umschalten:
im Tool `open_home` (Sprache, Farbschema, Hell/Dunkel/Auto, Chat-Farben).
Frontend: `src/lib/settings.svelte.ts`. Nicht im Session-Zustand.

Rückfragen (Umbenennen, Löschen bestätigen) laufen über einen eigenen Dialog
(`askConfirm`, `askText` in `src/lib/dialog.svelte.ts`, angezeigt von
`components/Dialogs.svelte`), kurze Hinweise über den Toast (`src/lib/toast.ts`); beide
binden Website und App-Hülle einmal ein. `confirm()`/`prompt()` des Browsers zeigt ein
MCP-App-iframe ohne `allow-modals` nicht, ein `<form>` sendet es ohne `allow-forms` nicht.
In MCP Apps wird die Seite bei offenem Dialog höher, damit der Chat Platz macht.

UI-Bausteine kommen aus Skeleton (`@skeletonlabs/skeleton-svelte`), Icons **immer** aus
Lucide (`@lucide/svelte`), und zwar nach Zweck: `frontend/icons.json` ordnet jedem Zweck
(Schlüssel in snake_case, z. B. `close`, `delete`, `tool_chat`, `status_error`) ein
Lucide-Icon zu, daraus macht `pnpm icons` (läuft vor `dev`, `check`, `test`, `build`)
`src/lib/icons.ts` (nicht eingecheckt). Im Code `import { icons } from "…/lib/icons"` und
`<icons.close class="size-4" aria-hidden="true" />`, zum Weiterreichen der Typ `Icon`. Ein
Icon tauscht man nur in `icons.json`; ein neuer Zweck bekommt dort einen eigenen Schlüssel,
auch wenn er dasselbe Icon wie ein anderer nutzt. `pnpm icons` bricht bei unbekannten
Namen ab (aktuelle Lucide-Namen, keine Aliase wie `trash-2`), ein Test prüft, dass jeder
Schlüssel benutzt wird und nur `icons.ts` Lucide importiert. Keine Unicode-Zeichen oder
eigenen SVGs als Icons.

Markdown zeigt `Markdown.svelte` (markdown-it, `lib/markdown.ts`) in Tailwinds
Typografie (`prose`), deren Farben in `app.css` auf die Theme-Farben zeigen. Rohes HTML
wird escaped und unsichere Links fallen weg, also taugt sie auch für fremden Text wie
Docstrings. Links öffnet in MCP Apps der Host (`openLink`), sonst ein neuer Tab. Die
Notizen des Wikis bringen einen eigenen Renderer mit (`render`, `lib/wiki-markdown.ts`:
Links zwischen Notizen, Bilder, Formeln als MathML mit Temml). Für
längere Tooltips gibt es `Tip.svelte`, einen Skeleton-Tooltip, der seinen Inhalt erst
beim Öffnen rendert. Man kann hineinfahren, Text markieren und scrollen: Scrollen schließt
ihn nicht, und wer mit gedrückter Taste über den Rand hinausfährt (Markieren,
Scrollbalken), behält ihn offen bis zum Loslassen.

## Session-Schema und Migrationen

Jede gespeicherte Session trägt `version` (Schema-Version, fehlt bei alten Sessions: 0).
Ändert sich die Form des Zustands so, dass gespeicherte Sessions nicht mehr passen
(Feld entfällt, wird umbenannt oder verschoben), kommt ein Migrationsschritt in
`backend/src/anyfield/migrations.py`, nicht in Modelle oder Tools:

1. `SCHEMA_VERSION` um eins erhöhen.
2. Schritt `_vN_to_vN+1` in `STEPS` eintragen: rohes JSON (dict) rein, rohes JSON raus,
   ohne I/O und ohne die aktuellen Modelle. So bleibt er gültig, wenn die Modelle sich
   später wieder ändern.
3. Test in `tests/test_migrations.py` mit einer Session, wie sie vorher gespeichert war.

Ein veröffentlichter Schritt wird nie mehr geändert; jede Änderung bekommt einen neuen.
Neue Felder mit Standardwert brauchen keine Migration.

Ein Schritt darf weitere Einträge anlegen (unter `_extra`, geschrieben nur wenn sie noch
fehlen): v2 → v3 macht aus jeder Session ein Projekt (ID = alter Key, so bleibt die Liste
`o:<owner>` gültig) mit dem Zustand als Wurzelknoten und eine Session `default` unter dem
alten Key; alte Links bleiben gültig. Im Layout heißt das Tool `session` jetzt `state`.

v3 → v4: Im Layout heißt `phantom_preview` jetzt `nifti_viewer`. Der Schritt ändert nur den
Zustand und steht darum auch in `STATE_STEPS`: Die Knoten des Verlaufs (`n:…`, unveränderlich,
über ihren Hash adressiert) werden nicht umgeschrieben, sondern beim Lesen migriert
(`migrate_node_json`, Undo, Redo, `goto_state`).

v5 → v6: `layout` entfällt aus dem Zustand. Die Anordnung liegt pro Nutzer und Session
unter `w:<user>:<session>`. Alte Layouts im Zustand werden verworfen (danach gilt die
Standard-Anordnung), weil sie keinem einzelnen Nutzer gehörten. Der Schritt steht auch
in `STATE_STEPS`, damit Verlaufsknoten das Feld beim Lesen verlieren.

Beim Start jedes Containers (`modal_app.web`) schreibt `migrate_modal_store` alle
Sessions in Dict und Volume auf die aktuelle Version um. Ein Marker im Dict
(`meta:schema_version`) lässt spätere Starts das überspringen; laufen mehrere Container
gleichzeitig los, schreiben sie dasselbe. Zusätzlich migriert der Store jede Session beim
Lesen: Während eines Deploys können Container mit altem Code noch Sessions im alten Format
schreiben. Eine Session mit neuerer Version als der Code wird abgelehnt.

### Layouts

Die Anordnung des Workspaces (`w:<user>:<session>`) hat eine eigene Version
(`LAYOUT_VERSION`, `version` im gespeicherten JSON, fehlt: 0). Ändern sich Form oder Tools
des Layouts: `LAYOUT_VERSION` erhöhen, Schritt in `LAYOUT_STEPS`, Test. Migriert wird beim
Lesen (`get_layout`, `migrate_layout_json`), das Ergebnis wird zurückgeschrieben; nach außen
geht das Layout ohne `version`.

v0 → v1: Die Datei-Tools sind eins, der File Explorer: Panels `file_list` (gleiche
Optionen) und `file_manager` werden `file_explorer`, Panels `file_upload` entfallen.

## Entwickeln

```sh
cd frontend && pnpm install && pnpm build      # dist/ wird vom Backend ausgeliefert (auch die MCP Apps)
cd backend && uv run pytest                    # Tests
cd backend && uv run -m anyfield               # Testserver im Speicher, ohne Login (Nutzer "dev")
cd frontend && pnpm dev                        # Web-App mit Hot Reload, Proxy auf den Testserver
# MCP App testen: http://localhost:5173/dev/app-host.html[?key=<session key>][&tool=open_phantom_browser|open_nifti_viewer]
```

Der Testserver ist nur für Tests und Frontend-Entwicklung; betrieben wird nur auf Modal.
Phantom-Katalog und Karten gibt es dort nur mit `MRX_GATEWAY_KEY` in der Umgebung
(Aufrufe ans echte Gateway). Lokal kein OAuth nötig: einfach den **persönlichen
API-Key** des Gateways eintragen (einmal angezeigt, erzeugen unter
`https://mcp.anyfield.net/keys`). Der Server schickt ihn als Bearer-Token, alle
Gateway-Aufrufe laufen dann als du:

```powershell
$env:MRX_GATEWAY_KEY = "mrx_..."   # sh: export MRX_GATEWAY_KEY=mrx_...
cd backend; uv run -m anyfield
```

Nur lokal: auf Modal gibt es keinen solchen Key, dort braucht jeder Gateway-Aufruf einen Login.

pnpm fehlt (Node ≥ 25 hat kein Corepack mehr): `npm install -g pnpm@10.28.0`.

## Deployment

Jeder Push auf `mcp-redesign` deployt nach Tests per GitHub Actions auf Modal
(Workspace mrx-org). Einmalig einzurichten:

1. Cloudflare Worker für `app.anyfield.net` auf die modal.run-URL aus dem Deploy-Log
   (steht auch in der Job-Zusammenfassung).
2. WorkOS AuthKit (Umgebung Production): `https://app.anyfield.net/mcp` als Resource
   Indicator, `https://app.anyfield.net` als CORS-Origin (`workos authkit cors set …`,
   ersetzt die ganze Liste).
3. Modal-Secrets im Workspace mrx-org: `workos-anyfield` (`WORKOS_AUTHKIT_DOMAIN`,
   `WORKOS_CLIENT_ID`, `WORKOS_CLIENT_SECRET`).
4. Modal-Token für mrx-org als Repository-Secrets `MODAL_TOKEN_ID` und `MODAL_TOKEN_SECRET`.
