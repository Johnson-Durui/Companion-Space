import { expect, test, type Page } from "@playwright/test";
import t from "../../apps/web/src/locales/zh-CN.json";

async function turnBoardTo(page: Page, selector: string) {
  const prev = page.getByTestId("board-pagination").getByRole("button", { name: t.classroom.boardPrevPage });
  while ((await page.locator(selector).count()) === 0 && (await prev.isVisible()) && (await prev.isEnabled())) {
    await prev.click();
  }
}

test("renders validated math, table, and plot blocks while invalid diagrams fail visibly", async ({ page }) => {
  await page.goto("/lessons/browser-board-lesson");
  await page.getByRole("button", { name: t.classroom.startText }).click();

  const diagram = page.locator('[data-kind="diagram"]');
  await expect(diagram).toContainText(t.classroom.boardRenderError, { timeout: 15_000 });
  await expect(diagram.getByText("flowchart TD")).not.toBeVisible();
  await diagram.locator("summary", { hasText: t.classroom.boardViewSource }).click();
  await expect(diagram.getByText("flowchart TD")).toBeVisible();

  await turnBoardTo(page, '[data-kind="plot"] svg');
  await expect(page.locator('[data-kind="plot"] svg')).toBeVisible({ timeout: 15_000 });
  await expect(page.locator('[data-kind="plot"] svg path.line').first()).toHaveAttribute("d", /L/);

  await turnBoardTo(page, '[data-kind="table"] table');
  await expect(page.locator('[data-kind="table"] table')).toBeVisible();

  await turnBoardTo(page, '[data-kind="math"]');
  await expect(page.locator('[data-kind="math"]')).toBeVisible();
  await expect(page.locator('[data-kind="math"]')).not.toContainText(t.classroom.boardRenderError);
  await expect(page.locator('[data-kind="math"] math')).toHaveCount(1);
});

