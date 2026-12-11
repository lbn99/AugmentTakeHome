# Intent

## 1. Interpretation and scope

The problem is a system of record for one question: who owns a fund, and how did that ownership come to be. A fund has a fixed number of units. Investors buy units from the fund, and later sell units to each other. Distributions, tax documents, and regulatory reports all depend on that answer being right, and on a reader being able to see the path that produced it.

I built the smallest ledger that can answer that question. Someone can create a fund with a fixed unit count, create investors, issue units from the unissued pool, transfer units between investors, and redeem units back to the fund. They can read a fund's current cap table, read that fund's event history, and ask which funds a given investor still holds.

I left prices out on purpose. The exercise is about trusting who owns a fund, not about what they paid.

I also left out distributions, tax documents, regulatory exports, fractional units, and share classes. Those depend on a trustworthy cap table, but they are not required to produce one. A database, authentication, a UI, and deployment are not the focus of this exercise. They are good upgrades to consider for a production-level backend.

## 2. Data model and invariants

Three records are enough.

A **fund** has an id, a name, and `total_units`. That total is chosen at creation and never changes. Units start unissued, held by the fund rather than by an investor. Fixing `total_units` up front serves three purposes: it reflects that an SPV is divided into a fixed pool of units, it acts as a conservation check so the ledger can reject over-issuance and verify that investor holdings plus unissued units always sum to the total, and it gives a stable denominator for calculating each investor's ownership percentage.

An **investor** has an id and a name. The same investor can hold units in more than one fund.

An **ownership event** is append-only. It is an `issue` (unissued pool to an investor), a `transfer` (investor to investor), or a `redemption` (investor back to the unissued pool). Each event stores the fund, the unit count, the source and destination investors, `occurred_at`, `recorded_at`, and `notes`. There is no update and no delete.

A redemption returns units from an investor to the fund and leaves the original issue in the history. It does not undo a transfer. A mistaken transfer is corrected by a transfer back to the original holder.

Current holdings are not stored. Both ownership questions are answered by reading the ledger. From the fund's perspective, the read shows which investors own that fund: for each investor, units received minus units given away. Unissued units are `total_units` minus units currently held by investors. From the investor's perspective, the same read shows which funds that investor still owns, and how many units they hold in each.

The system guarantees:

- `total_units` and every event's `units` are positive whole numbers.
- An issue cannot exceed the unissued pool. A transfer or redemption cannot exceed the units that investor currently holds. A transfer cannot be from an investor to themselves.
- After every accepted event, investor holdings plus unissued units equal `total_units`.
- The check and the append happen together under one lock, so two overlapping requests cannot spend the same units.
- `recorded_at` is set by the server when the event is accepted. The caller cannot choose it.
- `notes` is a string and defaults to empty. It is the place to say that an event corrects an earlier one. A correction is still a normal issue, transfer, or redemption, so the unit rules above still apply.

`occurred_at` is the business time of the change, and it is always stored as an ISO-8601 string. The caller may send it. If it is omitted, null, or blank, the server uses the current UTC time. A provided value is parsed and stored in that same form. A value that is not a timestamp is rejected. An offset is not required.

## 3. Key decisions

**An append-only event list, not a mutable balance.** The other option was a positions table that is overwritten when units move. That shows who owns the fund today and is a smaller implementation, but the previous number is gone, so a reader cannot tell an issuance from a purchase or a correction. Replaying events makes the cap table and the history the same record. The cost is that every read walks the event list. That is acceptable here and is called out in the ledger as the first thing to replace for a larger dataset.

**Redemption as a third event, with notes rather than a special correction type.** Issue and transfer alone cannot return units to the fund, so a mistaken issuance could only be fixed by editing history. A redemption closes the ledger under corrections. I considered a `corrects_event_id` link so a reader could tell a real sale back to the fund from an undo. I did not add that link. A free-text note is enough to explain intent in this version, and it does not pretend to be a structural guarantee. The trade-off is that nothing in the model stops someone from recording a real redemption with a misleading note, or a correction with no note.

**Optional caller-supplied business time, stored as one ISO-8601 string.** I first required `occurred_at` to include a timezone and rejected anything else. That made the API awkward to call, so the field is optional. The lost guarantee is that an offset is not required, so events from different zones are not yet safe to order by `occurred_at` alone. `recorded_at` remains the server's acceptance time.

**Ownership is derived in both directions from one event list.** A stored "investor to funds" index would make that query faster and could drift from the cap table. One derivation keeps the two answers from disagreeing.

## 4. Verification

Automated tests call the store, the ledger, and the HTTP API. Each API test gets a new empty store. They cover conservation across an issue, a transfer, and a redemption; an over-issue, an oversell, and a self-transfer; an unknown fund or investor; both ownership directions; and a rejected command that leaves ownership unchanged. An omitted `occurred_at` defaults to the recorded time.

I also ran the curl walkthrough in the README against the development server: create a fund, create investors, issue, transfer, then read the cap table, the event history, and one investor's funds.

## 5. AI usage

I used an AI coding assistant in Cursor to scaffold the Flask app and implement the store, ledger, routes, tests, and README. I treated that as a draft and changed it where the design was wrong or heavier than this version needed.

The assistant proposed SQLite; I kept an in-memory list and two dictionaries. It proposed a `corrects_event_id` link; I kept ordinary events plus `notes`. It required `occurred_at` to include a timezone; I left the field optional. I also asked for the investor-to-funds query and for direct tests of each public function rather than only one end-to-end path.

After the implementation, I asked the assistant to review the code as a senior engineer. I used that pass to store every `occurred_at` as an ISO-8601 string, and to leave concurrent id assignment and unit checks inside `append_event` as later work.

## 6. What comes next

The design breaks first when the process restarts: the record is gone. A durable database is the next step, with the same check-and-append rules inside one transaction.

The ownership read is the next part to optimize. Asking who owns a fund walks every event for that fund and adds up units received minus units given away. Asking which funds an investor holds repeats that walk for every fund. The work grows with the length of the history, not with the number of investors who currently hold units, so a long ledger makes a routine cap-table request expensive. I would keep a balance next to the event list and update it in the same locked write that appends the event. A read would then return the stored holdings. The event list would stay the source of truth: the balance can be rebuilt by replaying it, and a write that fails a unit check would change neither the list nor the balance.

Concurrent creates can still read the same next id and store two records under it. An in-process lock around that counter is not worth adding. A database identity column or sequence assigns the id inside the insert. That does not protect the unit balance: two transfers can still spend the same units unless the balance check and the event insert run in one transaction.

`append_event` checks the fund, the investors, and the event shape, but not the unit balances. Those checks live in the ledger, and the current routes go through it. The append should run the same checks and refuse the write, so a later caller cannot skip the ledger.

After that, I would require a timezone offset on `occurred_at`, add an optional link from a correction to the event it undoes, and add authentication before any shared deployment.
