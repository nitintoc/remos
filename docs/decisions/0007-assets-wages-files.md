# 0007: Assets, wages and files (M1)

Date: 2026-12-23. Status: the defaults the product owner approved for M1, plus how they were built.

**Wages are reachable only through two database functions.** The application role has no
privilege on the `wages` table at all. `wages_for_owner()` and `wages_add()` (security definer,
migration 0002) check inside the database that the signed-in user is an owner of the current
shop, and every reading is written to the new append-only table `wage_views`. The API checks the
role as well, so there are two independent locks. A test calls every API route as a member and
looks for a planted wage value in every response.

**Asset fields** are checked by one Pydantic model per kind. Unknown fields are refused, so a
wage cannot be stored as a person's field. Money is kept as exact text with two decimals.

**Paste from Excel** accepts English and German column names and German or English number
formats ("1.234,56", "1,234.56"). Nothing is saved while any row has an error; errors name the
row as numbered in the pasted block (header = row 1) and the column header.

**Files up to 100 MB.** The real type is read from the content; the name is never used as a
path (random key per shop). Next.js buffers bodies passing its `/api` rewrite and cuts them at
10 MB by default; `experimental.proxyClientMaxBodySize` is set to 100 MB + 1 byte so a larger
file still arrives too large and is refused, never silently shortened. This buffers up to
100 MB in the web container's memory per upload. Installed files live in the Docker volume
`files`; **backups (M5) must include it** together with the database.

**Out of date** is computed on reading (recursive query over `links`), not stored, so it can
never be stale itself. Nothing in M1 creates links yet; workflows do from M3.
