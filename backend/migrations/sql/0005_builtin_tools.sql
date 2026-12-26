-- M2 step 6: built-in tools are added to each shop by the product (section 9.2). One per shop:
-- if two requests add the same built-in at once, the second one is refused here.
create unique index tools_one_builtin on tools (org_id, builtin_key)
  where builtin_key is not null and version = 1;
