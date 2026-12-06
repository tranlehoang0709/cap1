# PA-04 Preference Rules — 31L.10C.6

## Approved behavior

Preferences are independent memory items. PA-04 supports:

- **CREATE:** add a preference after the existing readback and consent flow.
- **READ:** retrieve active, permitted preferences.
- **DELETE:** remove only the resolved preference selected by the user, after the existing readback, confirmation proof, authorization, Backend receipt, and readback checks.
- **Personalization:** use only current active preferences whose consent permits use.
- **Duplicate prevention:** repeating the same normalized preference must not create another active record. A different preference must use an independent record and must not overwrite an existing preference.

Preference UPDATE is not a supported business operation. If the user no longer likes a preference, prepare DELETE for that exact preference. Do not infer or write a replacement; a new preference is a separate CREATE with its own consent. A preference update request is blocked after exact target resolution and reports that the user can delete the old preference and add a new one.

The shared `memory.update` tool and Backend API remain available for supported personal-information and habit updates. The preference rule does not remove or broaden those shared operations.

PA-04 does not rank preferences, store an intensity or favorite value, select a “most liked” item, or maintain preference-change history. No schema fields or database tables are added for those concepts.

## Acceptance criteria

| ID | Acceptance criterion | Evidence/status |
|---|---|---|
| PA04-PREF-01 | Two distinct consented preferences persist as separate records and can each be read. | PASS_INTEGRATION, fixture |
| PA04-PREF-02 | Repeating the same normalized preference returns one record with the same ID. | PASS_INTEGRATION, fixture |
| PA04-PREF-03 | Declining CREATE leaves no record. | PASS_INTEGRATION, fixture |
| PA04-PREF-04 | UPDATE of a resolved preference is blocked before any write; generic UPDATE for personal information and habits remains available. | PASS_TEST |
| PA04-PREF-05 | Confirmed DELETE removes only the selected preference; another preference remains readable. | PASS_INTEGRATION, fixture |
| PA04-PREF-06 | Personalization no longer returns or uses a deleted preference while still using a permitted active preference. | PASS_TEST and PASS_INTEGRATION, fixture |
| PA04-PREF-07 | CREATE/DELETE require the existing user confirmation, scoped authorization, device/session binding, proof validation, Backend receipt, and readback. | PASS_INTEGRATION, fixture; device E2E pending |
| PA04-PREF-08 | No user-facing preference ranking, intensity, favorite selection, or change-history behavior is introduced. | Contract review |

## Verification boundary

Backend/MySQL fixture integration uses the existing 31L.10D runner and existing development service configuration. It is not Xiaozhi/Gemma device E2E and does not simulate consent by a real user. Device acceptance remains pending. The database schema remains at 37 tables; API routes, endpoints, model, system prompt, and firmware are unchanged.
