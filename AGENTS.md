# Agent instructions

This repository is **ParaLogic CRM**, a Frappe app split out of ERPNext v15. It is **not Frappe CRM**
(frappe/crm), and it is no longer stock ERPNext's CRM module. Documentation for either one, and your own knowledge
of them, doesn't describe this app: read the code in this repository.

It runs on [ParaLogic's frappe fork](https://github.com/ParaLogicTech/frappe), not stock Frappe. That fork's
FORK.md lists how it differs from upstream Frappe.

## Where it sits

frappe fork → **crm** → ParaLogic's ERPNext fork → product and client apps. Dependencies point downward:

- crm must not import from, or refer to, erpnext or any app above it. ERP behaviour belongs in erpnext, which
  extends crm through hooks.
- Some features still use ERPNext DocTypes (Employee, Customer, Supplier, …). They're behind guards that skip them
  when ERPNext isn't installed, or are only Link fields. Don't add new ones: new code works without ERPNext.

## Website API

`make_opportunity_from_lead_form`, the newsletter sign-up in `crm/crm/newsletter.py` (guest, POST) and the `crm.*`
functions in `crm/public/js/website_utils.js` are called by website apps. Keep their arguments and behaviour backward
compatible. Guests can send any value, so a new field they may set goes through the
`allowed_lead_form_opportunity_fields` hook, never straight from the request.

## Permission checks in whitelisted methods

crm's `hooks.py` sets `desk_only_whitelist`, so website (portal) users can't call its whitelisted methods. A method a
website user needs is marked `@frappe.whitelist(allow_website=True)` (or `allow_guest=True`), and then checks like any
other. Python calls aren't affected: other apps can still call crm's functions.

Any desk user can still call any whitelisted method, and frappe checks only read on the document before a doc method
runs. So each method checks what it returns or changes:

- **Returns a document's data:** read on that document. A mapper (`get_mapped_doc`) checks read on the source itself.
  Take the values a form sends as parameters rather than an `args` dict, so a request can't name other documents
  (e.g. a contact) whose data comes back.
- **Changes a document:** write (or submit/cancel) on it, unless all it does is `save()`/`insert()`/`submit()`, which
  check by themselves. A doc method that writes calls `self.check_permission("write")`.
- **Dropdown queries** (`doctype, txt, searchfield, start, page_len, filters`): set `doctype` to the table the query
  reads before calling `get_match_cond`/`get_filters_cond`, because the caller chooses that argument. Raw SQL adds
  `get_match_cond(<doctype>)`.
- **Does something a GET request keeps** (commits, queues a job, sends a message or calls an outside service):
  `methods=["POST"]`. frappe rolls back GET requests and checks the CSRF token only on POST.
- **Settings with nothing sensitive** need no check. Say so in the pull request.

Python code calls plain functions, and clients call APIs. A whitelisted method that only clients call keeps its name
and checks for itself. When Python also needs what it does, the work goes into a plain function that isn't
whitelisted, so Python callers (other methods, a document's own save, background jobs, other apps) never run checks
meant for requests, and the API becomes a wrapper next to it that checks, then calls the plain function. The wrapper
is named for its caller: `<name>_for_form` (a form script, its buttons and doc methods), `<name>_for_page` (a desk
page), `<name>_for_portal` (website users, with `allow_website=True`), `<name>_for_report` (a report's buttons or
filters) or `<name>_api` (external integrations), e.g. `get_customer_details` and `get_customer_details_for_form`.

A mapper is the one exception: its plain function takes `ignore_permissions: bool = True` and passes it to
`get_mapped_doc`, and its wrapper passes `False`, so `get_mapped_doc` runs its own read and create checks. Otherwise
don't take an `ignore_permissions` argument, and don't read other flags from `frappe.local.form_dict` or the
arguments: the client controls them. Throw with `frappe.throw(_("…"), exc=frappe.PermissionError)` for custom rules
and `frappe.has_permission(…, throw=True)` for doctypes.

## Rules for changes

- **Branch** from `version-16` and target `version-16` in pull requests. A change that also applies to v15 goes to
  `version-15` first and reaches `version-16` with the next forward merge.
- **Style**: tabs, double quotes. ruff `check --fix` and ESLint (with ESLint Stylistic) fix code but don't reformat
  it, so line breaks are the author's choice (aim for 120 characters). Hug brackets, put `and`/`or` at the start of
  a continued line, and add a trailing comma after the last item of a multi-line call, list or dict. When a call or
  signature gets too long for one line, put each argument or parameter on its own line. JS: semicolons, `function()`
  (no space), `{key: value}` (no spaces inside braces), `(x) =>`. More in [Conventions](#conventions).
- **Tests**: the test suite is maintained and CI must pass. Add or update tests for every change in behaviour, and
  run them with `bench --site <test-site> run-tests --app crm` on a site with only frappe and crm installed.
- **Cross-repo changes**: a pull request that needs an unmerged frappe change names that pull request in its
  description on a "Depends on" line; CI tests against its branch.
- **Whitelisted methods**: new or changed ones get type hints that match what callers send (frappe validates them; see
  [frappe's guide](https://github.com/ParaLogicTech/frappe/blob/version-16/AGENTS.md#type-hints-on-whitelisted-methods)).
- **Patches** go in `crm/patches.txt` and must be idempotent. Keep old patches, including ones no longer listed in
  `patches.txt`: they are migration history, even when they no longer match today's schema. Only a patch whose
  imports fail gets fixed (point it at the new location) or removed, file and `patches.txt` entry together.
- **DocType changes**: save through the Desk or `bench console` in developer mode, which exports the JSON. Don't
  hand-edit DocType JSON. Run `bench --site <site> migrate` before inspecting or saving anything stored as JSON
  (DocTypes, Reports, Print Formats, Workspaces, …): saving from an out-of-date database exports the old version and
  undoes newer changes in the repo.
- **Commit messages** follow Conventional Commits (`fix: …`, `feat: …`, `docs: …`), one subject line. So do pull
  request titles: `feat` makes the next release a minor one, anything else a patch.
- **Release notes**: a pull request users will notice fills in the template's "Release notes" section with one short
  sentence for System Managers on what they'll notice, no code names. Leave it empty for tests, CI and refactors.
  Outside a release pull request, don't edit `__version__` or `crm/change_log/`: the Prepare Release workflow
  writes them (see README "Releases").
- **No customer details**: don't name clients or quote client data in code, comments, commits or pull requests.
  Describe cases generically.

## Conventions

- **Comments**: minimal. Most code needs none. Add one short line only where a reader would otherwise get it wrong
  (a workaround, a trap, why an override exists), saying why, not what. Don't restate the code, repeat a comment, or
  describe the change: that belongs in the pull request.
- **Names**: name functions for what they do (`set_default_dimensions`, not `update_dimension`). A variable means what
  its name says: don't fold extra conditions into it (`has_company` stays "has a company field"). Put hardcoded
  exceptions in a short, named list (`exclude_doctypes`) so they can be extended. Use the words the app already uses.
  In shared code or on a shared DocType, a feature's functions and fields carry its name.
- **Existing helpers**: search for one before writing it, also under a similar name.
- **Behaviour that differs per DocType**: a method on the base controller with the usual answer, overridden in the
  DocTypes that differ, instead of checking `doc.doctype` in shared code.
- **Module layout**: classes first, module-level functions below them. A function goes below the code that calls it
  (`validate_budget_against` above `get_budget_against_doctypes`).
- **Status updates**: a document that affects another's status notifies it, and the other document decides and sets
  its own status. The caller doesn't dictate it.
- **Multi-line calls**: assign a multi-line query or `get_all` result to a variable before passing it on.
- **Conditions**: one early return per reason (`if (is_excluded) return;`), and plain conditions like
  `!a && !b && !c` over `!(a || b || c)`. Don't add flags or options for hypothetical future cases.
- **Lists of similar calls** (e.g. the `update_*(bootinfo)` calls in `boot_session`): keep the list's order when
  adding one, alphabetical where it already is.
- **Rounding**: always `flt(value, precision)` (Python `frappe.utils.flt`, JS global `flt`), never `round()` or
  `Math.round()`. Python's `round()` uses banker's rounding, so client and server results would differ.
- **Division**: guard any divisor that can be 0 or empty (qty, exchange or conversion rates, totals), with a fallback
  that fits the case, usually 0: `amount / qty if qty else 0`, `qty ? amount / qty : 0`. An exchange rate is 0 until
  the user enters it when none is on record for the date.
- **JS**: loops are `for (let x of list)`, not `.forEach()`. New code uses `this` and arrow callbacks; `let me = this`
  is the old style, fine where it's already used.
- **Form scripts** (`frappe.ui.form.on` objects and controller classes):
  - Handler order: lifecycle events first (`setup`, `onload`, `refresh`, then the helpers `refresh` uses such as
    `setup_buttons` or `setup_dashboard`), then field triggers. `company` is the first field trigger.
  - A blank line between handlers.
  - Inside a handler, set values first, then UI work (`set_dynamic_labels`, `toggle_display_*`, `hide_unhide_fields`)
    and async calls whose results update the form. Setup calls go first in `onload`.
