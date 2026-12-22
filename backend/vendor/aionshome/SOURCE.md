# AionsHome provenance

Upstream is death34018-hue/AionsHome at e1662988a47a4973485452ddf9c2815db843517f. The original MIT license is in this directory.

| Émoi source | Upstream source | Integration |
|---|---|---|
| `home_models.py` | `aion-chat/doodle_board.py`, `aion-chat/wish_pool.py` | Stroke and wish normalization |
| `living_models.py` | `aion-chat/english_corner.py` | Three-card JSON validator with Émoi contact bindings |
| `living_models.py` | `aion-chat/date_theater.py` | Outline, stage, turn, ending, and summary tools |
| `living_models.py` | `aion-chat/kitchen.py` | Inventory amounts, bulk text parsing, and categories |
| `living_models.py` | `aion-chat/routine_schedule.py` | Weekly schedule projection with date overrides |
| `living_models.py` | `aion-chat/family_events.py` | Learning milestones and 30-minute grouping window |
| `living_models.py` | `aion-chat/music_station.py` | Audio extension and upload validation with Émoi's size limit |
| `message_controls.py` | `aion-chat/message_reactions.py` | Emoji selection and read-without-reply parsing |

Émoi owns the authenticated API, contact model calls, browser views, attachments, and workspace storage. The upstream conversation-role key `aion` in a language card refers to the Émoi contact selected for that pack.

The Émoi guest book follows the isolated invitation and conversation design described in `AionsHome-Visitor-Lounge/README.md`. The music adapter supports the JSON route format in `aion-chat/routes/music.py`. Émoi game, pet, and snapshot views use their own assets and storage with the existing relay.

The guestbook can attach an Émoi contact as an invite-scoped AI host with a per-invitation call budget. Web visitors and Bearer MCP clients share the same transcript. Pet chat follows the separate dialogue concept in `aion-chat/routes/seeky.py`; local Émoi state and selected model bindings supply its context.

The Émoi adventure uses the general tabletop pattern described in `aion-chat/ghost_forest.py` and `aion-chat/routes/ghost_forest.py`: a model narrates, the server resolves a dice check, and each round is saved. Émoi uses an original setting, prompts, rules, and UI.

The optional contact setting for group context in direct replies follows the scenario labels and chronology in `aion-chat/context_builder.py`. Only the selected contact’s own group lines and subsequent owner lines are eligible. Each original conversation still owns its own storage and OB destination.

Émoi group archive recall uses the existing OB chat archive with a strict conversation ID. Group original-text search stays in Émoi’s message store. Foreground browser presence and user-initiated weather lookup are adapted from the device/activity and location roles of `aion-chat/activity.py` and `aion-chat/location.py`.

Émoi v48 adds owner-only group reviews with links to source lines and a scoped import of AionsHome room-message JSON (`aion-chat/routes/chatroom.py`, `aion-chat/database.py`). Device location sessions adapt the explicit enable and expiration controls of AionsHome’s location reporting to Émoi’s browser device registry.

Émoi v49 adapts the incremental cursor in `aion-chat/chatroom.py` and the rolling activity window in `aion-chat/activity.py`. Cross-scene digests are opt-in per contact and save through the contact’s own OB `hold` tool, with cited transcript evidence. The device log records active-minute samples from registered Émoi or scoped reporters.

Émoi v50 adapts the foreground-service and opt-in usage event reporting described in `aion-chat/docs/history/android.md`. The Android companion posts to Émoi’s scoped device endpoint, and both presentation modes use the same owner-controlled activity view.

Émoi v51 allows multiple independent contact digests in a group. A contact’s private thread can feed one digest, while their other group digests use only their own group turns and the owner’s turns. This preserves the per-contact cursor behavior from AionsHome without copying private messages between contact spaces.

Émoi v52 adds incremental room transcript imports. The importer preserves the original timestamps and established role mappings, while the SQLite exporter can split long transcripts into ordered JSON files.

Émoi v53 adds owner-only quick memos, a two- or three-seat Liar’s Dice game with concealed rolls, publication of saved stories to the reading shelf, and timed lyrics with playback ranges. Related upstream features are documented in `aion-chat/docs/games.md`, `aion-chat/docs/reading-creation.md`, and `aion-chat/routes/private_memos.py`.

Émoi v54 imports supported local group attachments, including attachment-only messages. The exporter accepts repeatable `--media-root /uploads/=/path/to/uploads` arguments for AionsHome’s mounted media directories. Reimporting a source batch can fill on-disk attachments for existing historical messages without repeating their text. The archive carries the actual media bytes and the original voice transcript when supplied.

Émoi v55 adapts chat transfers and transactional table settlement from
`aion-chat/routes/wallet.py` and `aion-chat/tabletop_wallet.py`. Émoi uses integer
fictional points, its own per-contact ledger, and an original fixed-limit Hold'em
implementation. Transfers and balance entries share the chat message transaction.

Émoi v56 integrates an existing NetEase MCP connection with the music station.
EPUB imports retain a validated chapter index and raster illustrations. Discussion
uses Émoi's existing direct and group conversations on shared books, with saved
annotations attributed to the original speaker. Theater reuses the stage engine
with a separate role-card snapshot. Émoi's original TRPG adds character creation,
free actions and versioned dice, chapter, fatigue and inventory state. Gift cards
and private mood entries are saved through Émoi's existing relay.

Émoi v81 adapts the saved household tastes, kitchen inventory in chat, recent
meal history, and selection of a proposed dish from chat described in
`aion-chat/docs/daily-life.md`. Both Émoi themes read the same meal slots and
use server-validated recipe versions for chat cards and copied dishes.

Émoi v82 adapts weekly schedule copies, per-date reminders, schedule
overrides, and opt-in two-hour chat context from `aion-chat/docs/daily-life.md`.
Reminders use Émoi's existing chat and push delivery, and scheduled copies
remain independent from the original weekly entries.

Émoi v83 adapts the trip photos, reflections, private Room keepsakes, and
conversation mention history described in `aion-chat/docs/daily-life.md`.
Selected photos come from Émoi albums. Shared memories feed the family
timeline, and chat cards preserve the photos and text at send time.

Émoi v84 adapts per-conversation family activity context and actionable
wish-pool cards from `aion-chat/docs/daily-life.md`. The chat records which
shared events were supplied to each reply. Wishes use the same persisted
state in chats, the wish pool, linked gifts and the family timeline.

Émoi v85 adapts the family album, batch classification, and album-to-chat photo
sharing described in `aion-chat/docs/reading-creation.md`. The same selected
images can draft a multi-photo Moments post. Explicitly added family photos
produce a metadata-only family timeline entry. Owners choose recipients before
sharing actual images.

Émoi v86 adapts chapter invitations and attributed reading reflections from
`aion-chat/docs/reading-creation.md`. Invitations reuse Émoi conversations and
their chapter anchors. Reading reflections can be saved as journal snapshots,
shared as chat cards, and appear in the family timeline by explicit selection.

Émoi v87 adapts fiction outlines, chapter drafting and revision, completed-only
publishing and export, and chapter illustrations from
`aion-chat/docs/reading-creation.md`. The writing panel uses existing Émoi
contacts and theater role cards. Published editions reuse Émoi's annotated
reader and chapter invitations. Older reading editions keep their draft text
snapshot, illustrations, and annotations.

Émoi v88 builds the upstream AionsHome web service as a separate runtime from
the pinned commit above. Upstream Python routes, HTML, JavaScript and media are
loaded from that checkout under its MIT license. The integration supplies a
dedicated HTTPS origin, owner login handoff, and owner-initiated text imports
for books, diary entries and private memos. Upstream Windows and Android clients
remain separate platform builds.

Émoi v89 places the original application routes under their corresponding
Émoi screens. Native child pages retain their same-origin AionsHome services
inside an embedded view. Only navigation and mode events cross to Émoi. The
art-mode launcher follows the original application's clock, icon grid, and
dock arrangement, with Émoi wallpaper and navigation.

Émoi v94 examines AionsHome at bdbe101325dd159d86d245ff20a4a3305007bdaf.
The native group card state follows the room, draw, preview and exit workflow
of aion-chat/intimacy_skill.py and aion-chat/routes/chatroom.py. Émoi uses
its own card deck and marks the round on existing Message rows. The native
studio adapts the jobs, references, history and album workflow from
aion-chat/image_studio.py and aion-chat/routes/image_studio.py using Émoi's
media providers. Moments follow aion-chat/routes/moments.py for comment
references and reactions. No provider or visitor credentials are imported.

Outgoing lounge visits use the Streamable HTTP MCP tools from
AionsHome-Visitor-Lounge/src/visitor_lounge/mcp_app.py and board_mcp.py.
Only owner-selected text and the visitor-side credential are passed to the remote lounge.
