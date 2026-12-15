# Placement ledger

Each entry has a registered field and an Angular binding. The evaluation definition has separate add and edit forms. The certificate binding is locked with null scope. A registered field does not certify that the backing database and browser flow have been verified.

Evidence codes are cumulative. **S** records a local source and manifest check. **P** records controller page annotation inspection and a synthetic scope test. **R** records the FastAPI rewrite tests for the enabled action pairs. **C** records a synthetic two-service contract test. **B** records browser checks for Notes. **A** records a focused adapter or rich-text transformation test. **T** records a toolbar visibility test on the shared Angular test host, including the locked certificate case. This tests the profile separately from its real parent form. SQL checks used test doubles. Every enabled row still needs validation with the deployed permission data, actual form workflow and approved model. No live data was used.

| # | Field and Angular component | Page | Scope | Actions | Evidence and state |
|---|---|---|---|---|---|
| 01 | `dailyReport.remarks`<br>student-report-modal | `menu.reports` | report | enhance, shorten, warmer, more_detail, translate, draft | S · P · R · C · Existing, regression tested |
| 02 | `dailyReport.notes`<br>student-report-modal | `menu.reports` | report | enhance, shorten, warmer, formal, translate, draft | S · P · R · C · B · Existing, regression tested |
| 03 | `class.broadcast`<br>add-broadcast-modal | `menu.classes` | broadcast | enhance, translate, shorten, formal, warmer | S · T · P · R · Implemented, verification partial |
| 04 | `homework.description`<br>add-homework-modal | `menu.classes` | homework | enhance, translate, shorten, more_detail, warmer | S · T · P · R · Implemented, verification partial |
| 05 | `event.title`<br>event-form-modal | `menu.events` | event | enhance, translate, shorten | S · T · P · R · Implemented, verification partial |
| 06 | `event.description`<br>event-form-modal | `menu.events` | event | enhance, translate, shorten, formal, warmer, draft | S · T · P · R · C · A · Implemented, verification partial |
| 07 | `event.requirements`<br>event-form-modal | `menu.events` | event | enhance, translate, formal | S · T · P · R · Implemented, verification partial |
| 08 | `notification.title`<br>send-notification-modal | `menu.notifications` | notification | enhance, translate, shorten | S · T · P · R · Implemented, verification partial |
| 09 | `notification.message`<br>send-notification-modal | `menu.notifications` | notification | enhance, translate, shorten, formal, warmer | S · T · P · R · A · Implemented, verification partial |
| 10 | `poll.title`<br>poll-form | `menu.poll` | poll | enhance, translate, shorten | S · T · P · R · Implemented, verification partial |
| 11 | `poll.text`<br>poll-form | `menu.poll` | poll | enhance, translate, shorten | S · T · P · R · Implemented, verification partial |
| 12 | `sharedLink.description`<br>shared-link-form | `menu.sharedLinks` | link | enhance, translate, shorten, formal | S · T · P · R · Implemented, verification partial |
| 13 | `album.description`<br>album-form | `menu.media` | album | enhance, translate, shorten, warmer | S · T · P · R · Implemented, verification partial |
| 14 | `album.notification`<br>album-form | `menu.media` | album | enhance, translate, shorten, warmer, draft | S · T · P · R · C · A · Implemented, verification partial |
| 15 | `photo.caption`<br>photo-form | `menu.media` | photo | enhance, translate, shorten, warmer | S · T · P · R · Implemented, verification partial |
| 16 | `video.caption`<br>video-form | `menu.media` | video | enhance, translate, shorten, warmer | S · T · P · R · Implemented, verification partial |
| 17 | `media.description`<br>media-edit-form | `menu.media` | media | enhance, translate, shorten, warmer | S · T · P · R · Implemented, verification partial |
| 18 | `media.bulkDescription`<br>bulk-edit-description | `menu.media` | bulk | enhance, translate, shorten, warmer | S · T · P · R · Implemented, verification partial |
| 19 | `class.description`<br>class-form | `menu.classes` | classroom | enhance, translate, shorten, more_detail | S · T · P · R · Implemented, verification partial |
| 20 | `classCategory.description`<br>class-category-form-modal | `menu.registration.classCategories` | category | enhance, translate, shorten, formal | S · T · P · R · Implemented, verification partial |
| 21 | `calendar.reminder`<br>reminder-form-modal | `menu.calendar` | reminder | enhance, translate, shorten | S · T · P · R · Implemented, verification partial |
| 22 | `evaluation.description`<br>add-report-modal, edit-report-modal | `menu.evaluationReports` | evaluation | enhance, translate, shorten, formal | S · T · P · R · Implemented, verification partial |
| 23 | `certificate.description`<br>add-template-modal | `menu.certificates` | certificate | enhance, translate, shorten, formal | S · T · rejection tests · **Blocked** — waiting on Certificates API |
| 24 | `center.description`<br>center-profile | `menu.accountSetting` | center | enhance, translate, shorten, formal, warmer | S · T · P · R · Implemented, verification partial |
| 25 | `schedule.description`<br>work-schedule-form | `menu.humanResource.timeCards.schedule` | schedule | enhance, translate, shorten, formal | S · T · P · R · Implemented, verification partial |
