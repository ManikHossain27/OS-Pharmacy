# User Management: User List and Roles & Permissions

Explored and tested 2026-11-05 on staging (`pms-sql-portal.ems24.co`, API `pms-sql-api.ems24.co`), pharmacy Manik Pharma (598), signed in as the
Owner. No requirement document exists for this module (Knowledge/ has Inventory and Sale only), so the expected results come from the screens,
the API and common sense; open questions are in section 3.

## 1. Screens and API

| Screen | Route | What it has |
|---|---|---|
| User List | `/user-list` | Tiles Total / Active / Inactive Users; filters User (type) and Roles (Search by role) with Reset Filters; Add New User; table Full Name, Phone Number, Roles, Max Sale Discount, Last Active, Status, Action; pagination |
| Add New User | drawer | Full Name, Phone Number (+880), User Type (Pharmacist, Doctor), User Role, Maximum Sale Discount Amount (%), Password, Confirm password, Status (Active), Cancel, Confirm New User |
| Roles & Permissions | `/roles` | Tile Total Roles; search by role name; Add New Role; table Roles Name, Total Users, Status, Action (view, edit, delete icons); pagination |
| Add / Edit Role | drawer | Role Name (2 to 60 characters), Status switch, permission grid: one row per screen with View / Create / Edit / Delete boxes and an All Permissions row (126 boxes = 122 grantable permissions + 4 header boxes) |
| View role | drawer | the same grid, read-only, with "Editable Yes / No" and the user count |

API (all `.../api/1.0.0/secured/`, Bearer token): `users/pharmacy/598?page=&size=`, `users/pharmacy/summary/598`, `roles/pharmacy/598?page=&size=`,
`roles/pharmacy/{roleId}/598` (`screens`: `["SALE_RECORD:VIEW", ...]`), `roles/pharmacy/screens/598` (grid catalogue: key, label, section, actions with
`grantable`), POST `roles/pharmacy/598`, PUT / DELETE `roles/pharmacy/{roleId}/598`.

State found: roles Owner (locked, not deletable, 1 user), Cashier (13 permissions), Manager (120), Pharmacist (18), all Active with 0 users except Owner;
**no staff user exists**, so User List is empty ("No users found").

## 2. Findings

* **Add / Edit Role works end to end.** Create sends `{alias, active, screens}` (201), edit is a PUT (200), delete asks "Delete <name>? Nobody has this
  role. It can't be brought back." and answers 204. Role names are unique ignoring case ("A role named X already exists." 400), 2 to 60 characters.
* **Permission grid rules.** Ticking Create / Edit / Delete ticks View of the row; unticking View clears the row; All Permissions ticks the column.
  Stored roles also contain non-grantable keys such as `SALE:VIEW` that have no box (the view dialog ticks only the grantable ones).
* **BUG-ROLE-001** Billing & Subscription has no permission row. **BUG-USER-001** the Owner role counts 1 user, User List 0. **BUG-USER-002** both Add
  drawers keep the typed text after Cancel.
* Observations: a role with no permission at all can be created (screens `[]`); the Add New User role list shows only active custom roles (never
  Owner) and an inactive role is not offered; changing the user type clears the chosen role; Maximum Sale Discount above 100 becomes 100, text becomes 0;
  letters are not accepted in the phone box.
* Not done on purpose: creating a staff user, typing a password, deleting or changing the Owner role. The automation does not create accounts or
  enter credentials, and the Owner role is the only way in.

## 3. Requirement questions for the product owner

1. Should a role without any permission be allowed (it can sign in and see nothing)? 2. Is Billing & Subscription Owner-only, or should the grid control it?
3. Should User List include the Owner? 4. Should the Add drawers reset after Cancel? 5. What happens to a user when their role is made inactive or
deleted (blocked while users exist?) 6. Is "Max Sale Discount" enforced at the POS for that user, and what is the default? 7. Can one phone number be
used for two staff accounts or for a staff account and a customer?

## 4. Test cases

Columns: ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks. Automation: `tests/user_management/` (roles, users, security).

### 4.1 User List (TC-USER)

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-USER-01 | User List page loads | Open User Management > User List | Tiles Total / Active / Inactive Users, Reset Filters, Add New User, seven columns | P1 | Pass | All shown; headers Full Name, Phone Number, Roles, Max Sale Discount, Last Active, Status, Action. | | Automated: users/test_user_list.py |
| TC-USER-02 | Tiles agree with the API | Compare tiles with users/pharmacy/summary | Tile = API; Total = Active + Inactive; rows = total | P1 | Pass | 0 / 0 / 0 and an empty table; API summary total 0. | | Automated |
| TC-USER-03 | Empty state | Pharmacy with no staff user | "No users found", footer 0-0 of 0 | P2 | Pass | "No users found", "Showing 0-0 of 0". | | Automated |
| TC-USER-04 | Owner counted the same on both screens | Compare Owner Total Users (Roles) with User List total | Same Owner counted, or User List says staff only | P2 | Fail | Owner role 1 user; User List 0 users. | BUG-USER-001 | May be by design: ask the product owner. Automated |
| TC-USER-05 | Quick Links | Click Sale, Inventory, Sale Return, Cash Closer | Each page opens | P3 | Pass | All four open. | | Automated |
| TC-USER-06 | Add New User form fields | Click Add New User | Eight fields, password boxes masked, status Active | P1 | Pass | Name, Phone (+880), User Type, User Role, Max Sale Discount, Password, Confirm password, Active. | | Automated: users/test_add_user_form.py |
| TC-USER-07 | Required fields | Confirm New User on an empty form | Five required messages, no request | P1 | Pass | Full name, Phone number, User role, Password, Confirm the password are required; nothing sent. | | Automated |
| TC-USER-08 | Phone validation | Type 1, 123, 12345678 in Phone; try letters | "Enter a valid phone number, e.g. 1712345678"; letters not accepted | P1 | Pass | Message shown; the box keeps no letters. | | Automated |
| TC-USER-09 | Select options | Open User Type and User Role | Types Pharmacist and Doctor; roles = active custom roles, never Owner | P2 | Pass | Types Pharmacist, Doctor; roles Cashier, Manager, Pharmacist. | | Automated |
| TC-USER-10 | Role cleared when the type changes | Pick Pharmacist + Cashier, change type to Doctor | Role selection cleared | P3 | Pass | Role box empty after the change. | | Automated |
| TC-USER-11 | Maximum Sale Discount limits | Type 150, -5, abc, 100, 0 | Kept between 0 and 100 | P2 | Pass | 150 becomes 100; text becomes 0 (OBS: no message). | | Automated |
| TC-USER-12 | Cancel resets the drawer | Type a name and phone, Cancel, Add New User again | Opens empty, nothing sent | P2 | Fail | Name and phone still filled. | BUG-USER-002 | Automated |
| TC-USER-13 | Access without a login | Open /user-list logged out; call the users API | Redirect to /login; API 401 | P1 | Pass | Redirected; 401 for the list and the summary. | | Automated: test_user_management_security.py |
| TC-USER-14 | Create a user | Fill every field, Confirm New User | User listed, Roles / Max Sale Discount / Active shown | P1 | Blocked | Not run: the automation does not create accounts. | | Needs a QA staff account created by the owner |
| TC-USER-15 | Duplicate phone | Add a user with an existing phone | Refused with a message | P1 | Blocked | Not run (needs a created user). | | |
| TC-USER-16 | Password rules and mismatch | Short password, mismatch, strong password | Rules shown; mismatch refused | P1 | Blocked | Not run: no password is typed by the automation. | | |
| TC-USER-17 | Edit, deactivate, reactivate a user | Row actions | Saved; Active / Inactive tiles move | P1 | Blocked | Not run (no staff user). | | |
| TC-USER-18 | Delete a user | Row action | Confirmation; removed; role Total Users down by one | P2 | Blocked | Not run (no staff user). | | |
| TC-USER-19 | Role filter, search and Reset Filters | Filter by role, search, Reset | List filters, Reset restores | P2 | Blocked | Not run (empty list). | | |
| TC-USER-20 | Max Sale Discount applies at the POS | Sign in as that user, give a larger discount | Discount above the maximum is refused | P1 | Blocked | Not run: needs a second login. | | |
| TC-USER-21 | Search box | Type rahim; clear it | Request carries search=rahim; "No users found" on a miss; clearing stops filtering | P2 | Pass | search=rahim sent; empty state shown; cleared. | | Automated: users/test_user_list_filters.py |
| TC-USER-22 | Role filter | Open "Search by role"; pick Cashier | Every role offered (Owner too); roleId of the role sent | P2 | Pass | Owner, Cashier, Manager, Pharmacist offered; roleId sent. | | Automated |
| TC-USER-23 | Reset Filters | Search + role, Reset Filters | Search and role cleared, unfiltered list requested | P2 | Pass | Both cleared; request has no search / roleId. | | Automated |
| TC-USER-24 | Items Per Page | Open the page-size select; pick 20 | 10, 20, 50, 100; size=20 sent | P3 | Pass | As expected. | | Automated |
| TC-USER-25 | Odd characters in search | Search ', <b>x</b>, 200 chars, backslash, Bangla/CJK | Page stays usable, no error toast | P2 | Pass | Page stays usable. | | Automated: test_search_with_odd_characters |
| TC-USER-26 | Valid phone accepted | Type 1712345678, Confirm New User | No phone message; other required messages remain | P2 | Pass | Phone message gone; Full name required remains. | | Automated |
| TC-USER-27 | Name of spaces refused | 5 spaces in Full Name, Confirm | "Full name is required" | P2 | Fail | No message for Full Name. | BUG-USER-004 | Automated (nothing submitted: other required fields empty) |
| TC-USER-28 | No horizontal overflow | 1366, 1024, 768, 390 px | No overflow | P3 | Pass | None. | | Automated: test_user_management_ui.py |
| TC-USER-29 | Accessible field names | Add New User drawer | Every field has a label / aria name | P3 | Pass | All named. | | Automated |
| TC-USER-30 | Percent sign in search | Type % | Page stays usable | P1 | Fail | Blank page, URIError: URI malformed; URL keeps search=%25. | BUG-USER-003 | Same family as the Product Catalog crash. Automated |
| TC-USER-31 | List state restored from the URL | Open /user-list?size=50&search=rahim&page=1 | Search box shows rahim, page size shows 50 | P3 | Pass | Both restored. | | Automated: test_user_management_navigation.py |
| TC-USER-32 | Bad input in Go to page | abc, 0, -3, 999 + Enter | Page keeps working, no toast | P3 | Pass | No error. | | Automated |
| TC-USER-33 | Esc closes Add New User | Type a name, press Esc | Drawer closes, nothing sent | P3 | Pass | As expected. | | Automated |
| TC-USER-34 | Tab order | Tab from Full Name | Focus goes to Phone Number | P3 | Pass | Phone. | | Automated |
| TC-USER-35 | Users API blocked without User List permission | Staff user (no User List): GET users/pharmacy/598 | 403 | P1 | Fail | 200 with every account (Owner, and in the second run a Doctor user too: name, phone, type, role); confirmed in two runs. | BUG-USER-005 | Automated: permissions/test_staff_permissions.py. READ_USER and CREATE_USER are in the profile of this role |
| TC-USER-36 | Staff user listed after the Owner created it | Owner: User List and Roles | Name, phone, role, 5 %, Active, Last Active time; role counts 1 user | P1 | Fail | Listed with role QA Limited Staff, 5 %, Active; Last Active "Never" after about 30 minutes of use; role Total Users 1. | BUG-USER-007 | Automated |
| TC-USER-37 | Max Sale Discount enforced (line discount) | Staff (5 %): POS line discount 10 % on 2 x Tk 50 | Refused or capped with a message | P1 | Fail | Accepted in full, cart Tk 90, no message (confirmed in two runs). | BUG-USER-006 | Automated; no sale completed |
| TC-USER-38 | Max Sale Discount enforced (general discount) | Staff (5 %): checkout general discount 10 % | Refused or capped with a message | P1 | Not Run | First run passed but the check read a figure that may not exist for this user: re-run after the fix | BUG-USER-006 | Automated: test_max_sale_discount_at_checkout |

### 4.2 Roles & Permissions (TC-ROLE)

| ID | Scenario | Steps | Expected | Pri | Status | Actual | Bug | Remarks |
|---|---|---|---|---|---|---|---|---|
| TC-ROLE-01 | Roles page loads | Open User Management > Roles & Permissions | Tile, search, Add New Role, four columns, the default roles | P1 | Pass | Total Roles 4: Owner, Cashier, Manager, Pharmacist. | | Automated: roles/test_roles_list.py |
| TC-ROLE-02 | Counts equal the API | Compare tile and Total Users with the API | Equal | P1 | Pass | Tile 4; Owner 1, others 0. | | Automated |
| TC-ROLE-03 | Owner listed first | Read the list order | Owner first | P3 | Pass | Owner, then alphabetical. | | Automated |
| TC-ROLE-04 | Owner role locked | Compare API flags and row controls | locked true, deletable false; fewer controls | P1 | Pass | locked true / deletable false; Owner row has fewer controls. | | Automated |
| TC-ROLE-05 | Default roles editable | API flags and row controls | Cashier, Manager, Pharmacist: unlocked, deletable, 3 controls | P2 | Pass | As expected. | | Automated |
| TC-ROLE-06 | View dialog equals the API | Open view of each default role | Ticked boxes = stored grantable permissions | P1 | Pass | Cashier, Manager, Pharmacist match (stored SALE:VIEW-type keys have no box). | | Automated |
| TC-ROLE-07 | Search | Type man, MAN, zzzqq, clear | Manager only (any case); empty on a miss; all roles after clearing | P2 | Pass | As expected. | | Automated |
| TC-ROLE-08 | Add form defaults | Click Add New Role | Empty name, Active, nothing ticked, a box for each grantable permission | P1 | Pass | 126 boxes = 122 + 4. | | Automated: roles/test_role_create.py |
| TC-ROLE-09 | Name required | Confirm with no name | Required message, no request | P1 | Pass | "Role name is required"; nothing sent. | | Automated |
| TC-ROLE-10 | Name length 2 to 60 and spaces | 1 char, 61 chars, spaces only, 60 chars | 1, 61 and spaces refused; 60 accepted | P1 | Pass | 1 char, 61 chars and spaces only refused; 60 characters accepted. | | Automated: test_name_length_and_spaces |
| TC-ROLE-11 | Duplicate name | Same name, other case, Cashier | 400 "already exists" | P1 | Pass | All three refused with "A role named X already exists." | | Automated |
| TC-ROLE-12 | Permissions stored | Tick Dashboard View, Sale Record Edit, Customer List Create | Stored screens = the ticks plus the View each needs | P1 | Pass | Request and stored role match. | | Automated |
| TC-ROLE-13 | New role listed and persistent | Create, read the list, reload | Active, 0 users, still there | P1 | Pass | As expected. | | Automated |
| TC-ROLE-14 | Double-click Confirm New Role | Double-click | One role | P2 | Pass | One role, one 201. | | Automated |
| TC-ROLE-15 | HTML in a role name | Name with an img onerror | Shown as text, nothing runs | P1 | Pass | Inert. | | Automated |
| TC-ROLE-16 | Create / Edit / Delete bring View | Tick Edit, then Delete | View ticked automatically | P1 | Pass | As expected. | | Automated: roles/test_role_permission_grid.py |
| TC-ROLE-17 | Unticking View clears the row | Tick Edit, untick View | Create / Edit / Delete cleared | P1 | Pass | As expected. | | Automated |
| TC-ROLE-18 | All Permissions column | Tick and untick All Permissions View | Every View box ticked, then cleared | P2 | Pass | As expected. | | Automated |
| TC-ROLE-19 | Every sidebar entry has a permission row | Compare the sidebar with the grid | All 21 entries | P1 | Fail | No row for Billing & Subscription. | BUG-ROLE-001 | Ask the product owner (Owner-only?). Automated |
| TC-ROLE-20 | Edit saves name, status and permissions | Edit a role | PUT 200; list updated | P1 | Pass | Renamed, Inactive, 2 permissions. | | Automated: roles/test_role_edit_delete.py |
| TC-ROLE-21 | Rename to an existing name | Edit to Manager | 400 "already exists" | P1 | Pass | Refused. | | Automated |
| TC-ROLE-22 | Cancel discards edits | Edit, Cancel | Nothing sent, role unchanged | P2 | Pass | As expected. | | Automated |
| TC-ROLE-23 | Inactive role not assignable | Create an active and an inactive role, open Add New User | Only the active role offered | P1 | Pass | Active role offered, inactive not. | | Automated |
| TC-ROLE-24 | Delete dialog and Cancel | Delete icon, Cancel | Names the role, "can't be brought back", role kept | P2 | Pass | As expected. | | Automated |
| TC-ROLE-25 | Delete a role | Delete, confirm | 204; gone from list, tile and API | P1 | Pass | As expected. | | Automated |
| TC-ROLE-26 | Delete a role that has users | Delete Cashier with a user | Blocked with a message | P1 | Blocked | Not run (no staff user). | | |
| TC-ROLE-27 | Access without a login | /roles logged out; roles API read and write | Redirect to /login; 401 | P1 | Pass | Redirected; 401 for GET and POST. | | Automated: test_user_management_security.py |
| TC-ROLE-28 | Cancel resets the Add Role drawer | Type a name, tick a box, Cancel, Add New Role | Opens empty | P2 | Fail | The typed name is still there. | BUG-USER-002 | Automated |
| TC-ROLE-29 | Permissions take effect at sign-in | Sign in as a user of a limited role | Only permitted screens and actions | P1 | Blocked | Not run: needs a staff account and a second login. | | |
| TC-ROLE-30 | Role with no permission | Create a role with nothing ticked | Refused or warned (product-owner answer 1) | P2 | Blocked | A role with `screens: []` is created. | | Requirement gap |
| TC-ROLE-32 | Owner role view | Open the view of Owner | Editable No; every grantable permission ticked | P2 | Pass | Editable No; 122 of 122 ticked. | | Automated: roles/test_role_list_controls.py |
| TC-ROLE-33 | Items Per Page | Page-size select; 20 | 10, 20, 50, 100; size=20 sent | P3 | Pass | As expected. | | Automated |
| TC-ROLE-34 | Paging over ten roles | 12 roles (API set-up), Next | Showing 1-10 of 12, then 11-12 of 12; the total stays 12 | P2 | Fail | Page 1: Total Roles 12, Showing 1-10 of 12. Page 2: Total Roles 11, Showing 11-11 of 11. | BUG-ROLE-002 | Automated: test_paging |
| TC-ROLE-35 | Odd characters in search | ', <b>x</b>, 200 chars, backslash, CJK | Page stays usable | P2 | Pass | Page stays usable. | | Automated |
| TC-ROLE-36 | Name trimmed | "   name   " | Stored without the outer spaces | P2 | Pass | Stored trimmed. | | Automated: roles/test_role_variants.py |
| TC-ROLE-37 | Unicode, punctuation, emoji name | Bangla letters, & . # ( ) / and an emoji | Saved and listed unchanged | P2 | Pass | Listed unchanged. | | Automated |
| TC-ROLE-38 | All Permissions stored | Tick All Permissions in all four columns | Every grantable permission stored | P1 | Pass | All 122 stored. | | Automated |
| TC-ROLE-39 | Inactive role listed | Create with Status off | Listed Inactive | P2 | Pass | Inactive. | | Automated |
| TC-ROLE-40 | Edit removes one permission | Untick one of two, save | Only that permission removed | P1 | Pass | One stored. | | Automated |
| TC-ROLE-41 | No horizontal overflow | 1366, 1024, 768, 390 px | No overflow | P3 | Pass | None. | | Automated: test_user_management_ui.py |
| TC-ROLE-42 | Role Name accessible name | Add New Role drawer | Label / aria name | P3 | Pass | Named. | | Automated |
| TC-ROLE-43 | Quick Links | Four buttons | Pages open | P3 | Pass | All four. | | Automated |
| TC-ROLE-44 | A page of 10 shows 10 roles | 12 roles, size 10 | 10 rows | P2 | Fail | 11 rows (API returns 11: Owner on top of the page). | BUG-ROLE-002 | Automated |
| TC-ROLE-45 | Percent sign in role search | Type % | Page stays usable | P1 | Fail | Blank page, URIError: URI malformed. | BUG-USER-003 | Automated |
| TC-ROLE-46 | API refuses a bad role name | POST alias empty, 1 char, 61 chars | 400 | P2 | Pass | 400 each. | | Automated: roles/test_role_api_validation.py |
| TC-ROLE-47 | API refuses an unknown permission key | screens NO_SUCH_SCREEN:VIEW | 4xx | P2 | Pass | 4xx. | | Automated |
| TC-ROLE-48 | API refuses an unknown action | DASHBOARD:EXPLODE | 4xx | P2 | Pass | 4xx. | | Automated |
| TC-ROLE-49 | Missing role on GET | GET role id 999999999 | 404 | P2 | Pass | 404. | | Automated |
| TC-ROLE-50 | Missing role on PUT / DELETE | PUT, DELETE id 999999999 | 404 | P2 | Pass | 404, 404. | | Automated |
| TC-ROLE-51 | Client cannot set locked / userCount / id | POST with those fields | Ignored: unlocked, 0 users, new id | P1 | Pass | Ignored. | | Automated |
| TC-ROLE-52 | Wrong-typed or broken body | alias null, active "yes", screens text, broken JSON | 4xx, never 5xx | P2 | Pass | 4xx each. | | Automated |
| TC-ROLE-53 | Duplicate permission in the body | DASHBOARD:VIEW twice | Stored once | P3 | Pass | Stored once. | | Automated |
| TC-ROLE-54 | Esc closes Add New Role | Type a name, Esc | Closes, nothing sent | P3 | Pass | As expected. | | Automated: test_user_management_navigation.py |
| TC-ROLE-55 | Refresh with the drawer open | Reload | List shows, no drawer, nothing sent | P3 | Pass | As expected. | | Automated |
| TC-ROLE-56 | Keyboard reaches the Status switch | Tab from Role Name | Switch focused within three Tabs | P3 | Pass | Reached. | | Automated |
| TC-ROLE-57 | List state restored from the URL | /roles?size=20&search=man&page=1 | Search box man, page size 20, Manager only | P3 | Pass | Restored. | | Automated |
| TC-ROLE-58 | Bad input in Go to page | abc, 0, -3, 999 | List keeps working | P3 | Pass | No error. | | Automated |
| TC-ROLE-59 | Every sidebar link has a grid row | Open every sidebar group | Each link name is in the grid | P2 | Pass | All sidebar links have a row. | | Automated. Billing & Subscription is a group header without a link, so BUG-ROLE-001 (TC-ROLE-19) still stands |
| TC-ROLE-60 | Staff signs in with the assigned role | Sign in as User manik | Profile: role QA Limited Staff, type PHARMACIST, a name, permissions listed | P1 | Pass | As expected (111 permissions). | | Automated: permissions/test_staff_permissions.py |
| TC-ROLE-61 | Sidebar follows the role | Staff sidebar | Settings, User Management and Billing & Subscription absent; permitted screens present | P1 | Pass | Settings, User Management and Billing & Subscription hidden; the other 18 entries shown. | | Automated |
| TC-ROLE-62 | Forbidden pages denied | /user-list, /roles, /settings/sale-config as staff | 403 page | P1 | Pass | "403 Sorry, you are not authorized to access this page. Go To Home". | | Automated |
| TC-ROLE-63 | Roles API denies the staff | GET list, GET screens, POST, PUT own role | 403 | P1 | Pass | 403 "Permission Denied. Permission: View / Create / Modify Role". | | Automated |
| TC-ROLE-64 | Permitted pages open | /sale, /sale-record, /due-collect, /customer as staff | Open | P1 | Pass | All open. | | Automated |
| TC-ROLE-65 | Removing a permission reaches the signed-in user | Owner removes Due Collect from the role; staff reloads | Sidebar entry gone, URL 403 | P1 | Pass | Entry gone and /due-collect denied; restored afterwards. | | Automated |
| TC-ROLE-66 | Inactive role blocks its users | Owner sets the role inactive | Staff API / pages refused | P1 | Pass | Refused; role set active again. | | Automated |
| TC-ROLE-67 | A role with users cannot be deleted from the list | Roles list, row of QA Limited Staff | No delete control (users = 1) | P1 | Not Run | | | Automated: test_role_with_users_has_no_delete |
| TC-ROLE-70 | Permission grid equals the 122-step snapshot | Compare GET roles/pharmacy/screens/598 with test_data/permission_catalogue.json | 46 screens, 122 grantable permissions, same keys and actions | P2 | Not Run | Not run yet. | | Automated: permissions/test_incremental_role.py |
| TC-ROLE-71 | One more permission per step, 122 steps | One role and one pharmacy user. Start with Dashboard View; per step tick ONE more box in Edit Role until every permission is granted; after each step the user signs in again in a fresh browser context | (1) saved role = previous + the ticked key (+ the View the app adds); (2) session permissions gain only that key; (3) sidebar shows exactly the menus allowed; (4) a new View opens its page and no create / edit / delete control shows without its permission; (5) a new Create / Edit / Delete shows its control; (6) at step 1 every other page is blocked by direct URL | P1 | Not Run | Not run yet: 122 steps, about 3 to 4 minutes each, run in batches (INCR_COUNT) with the results kept in reports/incremental_role_state.json. | | Automated: permissions/test_incremental_role.py (control checks are a heuristic, see page_controls.py) |
| TC-ROLE-72 | Clean-up of the incremental role | INCR_CLEANUP=1 | Staff user back on QA Limited Staff, role deleted, recorded results removed | P3 | Not Run | Not run yet. | | Automated: permissions/test_incremental_role.py |
| TC-ROLE-73 | Incremental role model and keyword runner (offline) | Run permissions/test_role_model_offline.py | 122 steps over 46 screens; a Create / Edit / Delete adds its View; the role only grows; sidebar and page map; the run range resumes; keywords of the flow are defined; clean-up keywords run after a failure | P2 | Pass | 10 checks pass (2026-11-12), no browser and no login. | | Automated: permissions/test_role_model_offline.py |

## 5. Run log

* 2026-11-05 first run: 24 failed, 17 passed. Cause: test-code (the roles API helper had no Authorization header; the drawers close on Escape; the Add drawers
  open before they finish sliding in). Fixed in `pages/user_management/`.
* 2026-11-05 re-runs: 38 of 42 tests pass. The last test-code fix: wait for a closing drawer before pressing Cancel. The 4 failing tests are bugs: BUG-ROLE-001 (TC-ROLE-19), BUG-USER-001 (TC-USER-04) and BUG-USER-002 (TC-USER-12 and TC-ROLE-28).
* 2026-11-05 gap-audit run (21 more tests, then 3 more split out): 17 passed, 4 failed; re-run of the changed tests confirmed the bugs BUG-USER-003 (a percent sign blanks User List and Roles), BUG-USER-004 (spaces-only Full Name), BUG-ROLE-002 (11 rows on a page of 10; the total changes between pages). Total now 66 tests: 57 pass, 9 fail on the 6 bugs of this module (the edited TC-ROLE-34 test was not re-run after its last edit).
* 2026-11-05 second gap-audit run (navigation and API validation): 18 of 18 pass, so 75 of 84 tests pass in all; the 9 failing tests are the known bugs.

## 6. Test fixtures left in the pharmacy

* Role **QA Limited Staff** (id 1952): every permission of the Owner except Settings, User List and Roles & Permissions (118 permissions). It is meant
  for a QA staff user created by the product owner, to check what a limited login can see and do (TC-USER-14..20, TC-ROLE-26, 29). It is not removed by
  the test fixtures (their clean-up deletes only roles named `QA Role ...`). No staff account was created by the automation.
* 2026-11-05 permission run with a real staff login (User manik, role QA Limited Staff, signed in by the product owner; the session is reused from `playwright/.auth/staff_state.json`, captured with `tools/capture_login_state.py`): 7 of 11 passed first time; the failures were BUG-USER-005 (users API open), BUG-USER-006 (Max Sale Discount not enforced), BUG-USER-007 (Last Active "Never") and one test mistake (a role with a user has no delete icon, which is right). The two changed tests are TC-ROLE-67 and TC-USER-38.

## 7. How the staff login works in the automation

* The accounts are created by the product owner in User List (the automation never creates an account). They are listed in
  `test_data/staff_users.json` (git-ignored; copy `test_data/staff_users.example.json`, one entry per account: `label`, `display_name` as User List
  shows it, `phone` as typed in the login form, `password`, and optionally `user_type`: `Pharmacist` (default) or `Doctor`, the two types the Add New User form offers).
  TC-ROLE-60 checks that the profile reports the same user type. Loader and checks: `utils/staff_users.py`, `tests/user_management/test_staff_users_file.py`.
* `tests/user_management/permissions/conftest.py` builds the staff browser context from the saved session of the selected user
  (`QA_STAFF_LABEL`, default the first; file `playwright/.auth/staff_<label>_state.json`). When the session is missing or has expired the `staff`
  fixture signs the user in again through `LoginPage.login` (the project's single login routine, also used for the Owner) and saves the new
  session, so a long run survives the one-hour token life.
* **Staff user per pharmacy (checked 2026-12-02 through GET users/pharmacy/{id}):** Manik Pharma B-1 (602) has ONE staff user, **John Doe** (label `b1`, phone 01521503624, type Pharmacist, active). Run the B-1 role tests with `QA_STAFF_LABEL=b1`; the password is in `test_data/staff_users.json` (git-ignored - it is deliberately not copied into this tracked document). The default first entry, `qa1` User manik, is NOT a user of B-1, so every role test that assigns a role stops at `assign_role` without `QA_STAFF_LABEL=b1`. `b2` (Rahmana Begum, 01521503623) is listed for B-2 (not checked). The role tests change John Doe's role while they run; the `assign` fixture puts him back afterwards.
* `QA_STAFF_ROLE` (default `QA Limited Staff`) is the role the staff user normally holds; the end-to-end tests assign temporary roles to the user
  and always put this one back.
* `tools/capture_login_state.py <file>` remains for signing in by hand (a person types the credentials); `AUTH_STATE_STAFF=<file>` points a run at that
  session when there is no JSON file.
* Run: `pytest tests/user_management/permissions` (all of it) or `-k only_the_assigned_permissions` (the four role-assignment scenarios, about 10 minutes each).

* 2026-11-05 permission run by the product owner with three staff accounts (qa1 User manik, qa2 Lars Sears, qa3 Anika Jennings; the code signed qa1 in from `staff_users.json`): 16 tests, 8 passed, 8 failed in 19 minutes. Passed: TC-ROLE-60 to 66 (profile, sidebar, 403 pages, roles API denied, permitted pages open, a removed permission and an inactive role reach the user) and TC-USER-38 (not trusted: see its row). Failed on the app: TC-USER-35 (users API open, now also showing a Doctor) and TC-USER-37 (10 % line discount accepted for a 5 % user). Failed on my test code, fixed afterwards: the four role-assignment scenarios (the profile was read from the SPA's cache, so it looked empty and the fixture signed the user in again for every test: the profile is now fetched from the API), TC-ROLE-67 (a role can hold 2 users) and TC-USER-36 (it assumed one staff user with 5 %; it now compares with the stored value of the named user). The run left no temporary role and put the staff users back on their roles.

## 8. Incremental role test: run it without a manual login

`tests/user_management/permissions/test_incremental_role.py` (TC-ROLE-70 to 72) builds one role up one permission per step (122 steps) and checks the staff user after every step.
Layers: data in `test_data/` (`permission_catalogue.json`, `sidebar_map.json`, `incremental_role_flow.json`), the expectation model `utils/role_model.py`,
the keyword library `utils/keywords/role_keywords.py` with the runner `utils/keywords/runner.py`, the page objects (`RolesPage`, `UserListPage`, `StaffSession`,
`page_controls`) and the thin test file. A step is a list of keywords in the flow file, so a check is added or reordered in the data, not in the test.

* **Credentials**: the Owner's phone and password in `.env` (`LOGIN_PHONE`, `LOGIN_PASSWORD`), the staff user in `test_data/staff_users.json`
  (format in `staff_users.example.json`). Both are typed only by `LoginPage.login`. The Owner signs in again whenever the session expires (about an hour);
  the staff user signs in again in a fresh browser context after every step. Do not set `AUTH_STATE` or an empty `LOGIN_PASSWORD` for this run.
* **Run**: `pytest tests/user_management/permissions/test_incremental_role.py -k step --headed-run` (the next 8 steps; results in `reports/incremental_role_state.json`, a run resumes
  where the last stopped), `INCR_COUNT=122` for all of them (several hours), `INCR_FROM` / `INCR_TO` for a range, `INCR_CLEANUP=1 ... -k cleanup` to put the staff user back on `QA Limited Staff`
  and delete the role. `permissions/test_role_model_offline.py` needs no browser.
* **Session permissions**: the session lists API codes (`READ_USER`, `CREATE_USER`...), not the role's keys; the test checks that nothing is lost and records the codes each permission adds.
* **Controls (checks 4 and 5)**: a heuristic on visible Add / New / Create, Edit and Delete buttons and the row action icons; icons carry no label, so Edit / Delete are notes to check by hand.
* The staff user stays on `QA Incremental Role` between runs: run the clean-up before the other permission tests.
