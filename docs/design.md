# Designing Evil Connectors

Our goal is to make Evil Connectors the best place to look at and query your own data. It should look good, respond quickly and be easy to navigate on a laptop or larger screen. We prioritise everyday work with the sources we support over adding every possible source.

## Ten rules

1. **Keep three areas.** Put new features in Explore, Query or Move data. Saved queries belong in Query and pipelines in Move data, so neither needs a new top-level menu item.
2. **Open any table in two actions from anywhere.** Open search, then select a table by name. Show its connection and schema so people can distinguish two tables called `orders`.
3. **Give each screen one main action.** In the SQL editor, make **Run query** obvious. Put secondary actions such as saving a copy in a menu.
4. **Reuse the same controls.** Share one results grid, SQL editor, form style and confirmation dialog. Copying a cell should work the same in a table preview and a join result.
5. **Give the data room.** Keep headers small and let wide tables use the workspace. Use cards for summaries and compact rows for lists so more records fit on screen.
6. **Start read-only.** Make write mode visibly distinct. Before saving, show the destination and what will change, such as the old and new values in an edited row.
7. **Desktop first.** Design for a laptop or larger screen (1280px and up) with a mouse and keyboard, and use the space: side-by-side panels, dense tables, shortcuts for frequent actions such as Ctrl+Enter and Ctrl+K. On a narrow window or phone, pages stay readable and simple tasks work, such as checking a pipeline or browsing a table. Complex editing, such as the pipeline canvas and SQL work, may be desktop only if the page says so. Every palette works in light and dark.

   Keep focus visible. Use Tab to move between controls, Enter to activate them and Esc to dismiss menus and dialogs. An alternative to dragging can live elsewhere, such as the pipeline list form.

8. **Explain what happens next.** Give every screen loading, empty and error states. Tell people when to wait for a schema, how to add a first connection or how to retry a failed request.
9. **Use colour for status.** Keep decoration neutral so a failed connection stands out. Pair colour with a label such as **Failed**.
10. **Make each feature earn its place.** Look for weekly use across several sources without a new menu item. Filtering the shared results grid helps everyone who checks a table or runs a query.

Use the [Styleguide page](../frontend/src/pages/StyleguidePage.vue) at `/styleguide` to check components and design tokens.

## Known gaps

- The [results grid](../frontend/src/features/workspace/components/ResultGrid.vue) has no built-in sort, filter, copy or export controls.
- The [SQL console](../frontend/src/features/workspace/components/SqlConsole.vue) uses a plain textarea without syntax highlighting or completion.
- The [desktop layout](../frontend/src/components/layout/AppLayout.vue) caps the workspace at `max-w-7xl`, leaving space unused beside wide tables.
- The [dashboard](../frontend/src/features/dashboard/DashboardPage.vue) puts activity, recent queries, recent connections and favourites on one screen, making it harder to pick a starting point.
- In narrow windows the mobile menu can stay open after navigation, covering the page a user just opened.

## UI review

- [ ] Which area owns this change? Can I open a table in two actions?
- [ ] At 1280px and above, is the main action clear and does the data use the space?
- [ ] Do shared controls, shortcuts and visible focus work in every palette and mode?
- [ ] Do loading, empty and error states give a next step? Can I review writes before saving?
- [ ] On narrow screens, can I read the page, finish simple tasks and tell when editing needs a desktop?

Include a desktop screenshot in the PR. Add a narrow screenshot only for layout changes. Explain any rule the change breaks.
