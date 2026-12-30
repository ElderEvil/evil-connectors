import { expect, test, type Page } from "@playwright/test"

async function mockKafka(page: Page) {
  const id = "00000000-0000-4000-8000-000000000017"
  const unexpected: string[] = []
  await page.route(`**/api/v1/dashboard/connections/${id}/visit`, (r) =>
    r.fulfill({ status: 204 }),
  )
  await page.route(`**/api/v1/connectors/${id}**`, (r) => {
    const url = new URL(r.request().url())
    const path = url.pathname.split(id)[1]
    if (r.request().method() !== "GET") unexpected.push(r.request().method())
    if (!path)
      return r.fulfill({
        json: {
          id,
          name: "Shop events",
          driver: "kafka",
          endpoint: "localhost:9092",
          can_manage: false,
          can_write: false,
        },
      })
    if (path === "/kafka/topics")
      return r.fulfill({
        json: [
          { name: "orders", partitions: [0, 1] },
          { name: "payments", partitions: [0] },
        ],
      })
    if (path === "/kafka/groups") return r.fulfill({ json: ["analytics"] })
    const query = url.searchParams
    if (path === "/kafka/lag")
      return r.fulfill({
        json: {
          committed: "10",
          end: "14",
          lag: query.get("partition") === "1" ? "4" : "2",
        },
      })
    if (path === "/kafka/messages") {
      const start = query.get("start")
      const offset =
        start === "latest" ? "40" : start === "earliest" ? "0" : start
      return r.fulfill({
        json: {
          earliest: "0",
          end: "9007199254740999",
          next_offset: start === "earliest" ? "20" : null,
          messages: [
            {
              offset,
              key: "order-1",
              headers: [["source", "demo"]],
              timestamp_ms: 1700000000000,
              truncated: false,
              value: JSON.stringify({ topic: query.get("topic"), offset }),
            },
          ],
        },
      })
    }
    unexpected.push(path)
    return r.fulfill({ status: 404 })
  })
  return { id, unexpected }
}

test("inspect a Kafka partition and group without writing offsets", async ({
  page,
}) => {
  const { id, unexpected } = await mockKafka(page)
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await page.goto("/connections/" + id)
  await expect(page.locator("pre")).toContainText(' "40"')
  await expect(page.getByText("SQL console")).toHaveCount(0)
  await page.getByLabel("Consumer group").selectOption("analytics")
  await expect(page.getByText("Lag 2")).toBeVisible()
  await page.getByLabel("Partition", { exact: true }).selectOption("1")
  await expect(page.getByText("Lag 4")).toBeVisible()
  await button("Earliest").click()
  await button("Next").click()
  await expect(page.getByText("#20", { exact: true })).toBeVisible()
  await button("Previous").click()
  await expect(page.getByText("#0", { exact: true })).toBeVisible()
  await page.getByLabel("Offset", { exact: true }).fill("9007199254740993")
  await button("Go").click()
  await expect(page.getByText("#9007199254740993")).toBeVisible()
  await button("payments").click()
  await expect(page.locator("pre")).toContainText("payments")
  await expect(page.getByLabel("Partition", { exact: true })).toHaveValue("0")
  expect(unexpected).toEqual([])
})

test("Kafka requires credentials for SASL and defaults to TLS", async ({
  page,
}) => {
  await page.goto("/connections")
  await page.getByRole("button", { name: "New connection" }).click()
  await page.locator("#connection-driver").selectOption("kafka")
  await expect(page.locator("#kafka-mode")).toHaveValue("verify-full")
  await page.locator("#connection-name").fill("Demo")
  await page.locator("#kafka-brokers").fill("broker:9092")
  await page.locator("#kafka-mode").selectOption("SCRAM-SHA-256")
  await expect(page.locator("#kafka-password")).toHaveAttribute(
    "type",
    "password",
  )
  await page.getByRole("button", { name: "Test connection" }).click()
  await expect(
    page.getByText("Enter the SASL username and password"),
  ).toBeVisible()
})

test("follow, filter and resume from a precise partition offset", async ({
  page,
}) => {
  const { id, unexpected } = await mockKafka(page)
  const requests: unknown[] = []
  const button = (name: string) =>
    page.getByRole("button", { name, exact: true })
  await page.routeWebSocket(`**/connectors/${id}/kafka/live`, (ws) => {
    let first = true
    ws.onMessage((raw) => {
      if (first) {
        first = false
        return
      }
      if (raw === "next") return
      requests.push(JSON.parse(String(raw)))
      const msg = {
        offset: "9007199254740993",
        timestamp_ms: null,
        key: "order-9",
        headers: [["source", "warehouse"]],
        value: "shipped",
        truncated: false,
      }
      const messages =
        requests.length === 1
          ? [msg]
          : requests.length === 2
            ? [
                {
                  ...msg,
                  offset: "9007199254740994",
                  key: "order-10",
                  value: "paid",
                },
              ]
            : []
      ws.send(
        JSON.stringify({
          messages,
          next_offset:
            requests.length === 1 ? "9007199254740994" : "9007199254740995",
        }),
      )
    })
  })
  await page.goto("/connections/" + id)
  await button("Live").click()
  await expect(page.getByText("0.2 msg/s")).toBeVisible()
  await button("Pause").click()
  await expect(page.locator("summary")).toHaveCount(1)
  await button("Resume").click()
  await expect(page.locator("summary")).toHaveCount(2)
  expect(requests[1]).toEqual({
    topic: "orders",
    partition: 0,
    offset: "9007199254740994",
  })
  const filter = page.getByLabel("Filter messages")
  await filter.fill("PAID")
  await expect(page.locator("summary")).toHaveText(/order-10/)
  await filter.fill("warehouse")
  await expect(page.locator("summary")).toHaveCount(2)
  await filter.fill("order-9")
  await expect(page.locator("summary")).toHaveCount(1)
  await page.getByLabel("Partition", { exact: true }).selectOption("1")
  await expect(page.getByText(/Waiting for new messages/)).toBeVisible()
  expect(requests[2]).toEqual({ topic: "orders", partition: 1 })
  await expect(filter).toHaveValue("")
  await button("Back to browse").click()
  await expect(button("Earliest")).toBeVisible()
  expect(unexpected).toEqual([])
})
