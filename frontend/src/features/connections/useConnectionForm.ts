import { computed, watch } from "vue"
import { z } from "zod"
import type { ConnectorDriver, ConnectorPublic } from "@/client"
import { useZodForm } from "@/lib/form"
import { drivers } from "./drivers.gen"

const driverIds = Object.keys(drivers) as [
  ConnectorDriver,
  ...ConnectorDriver[],
]

function isServer(driver: ConnectorDriver) {
  return drivers[driver].port !== null
}

function initialValues(connector?: ConnectorPublic | null) {
  const driver: ConnectorDriver = connector?.driver ?? "postgres"
  return {
    name: connector?.name ?? "",
    driver,
    endpoint: connector?.endpoint ?? "http://127.0.0.1:9000",
    region: connector?.region ?? "us-east-1",
    accessKey: connector?.access_key_id ?? "",
    host: connector?.host ?? "localhost",
    port: String(connector?.port ?? 5432),
    database: connector?.database ?? "",
    username: connector?.username ?? (driver === "postgres" ? "postgres" : ""),
    sslmode: connector?.sslmode ?? "",
    password: "",
    path: connector?.path ?? "",
  }
}

export type ConnectionForm = ReturnType<typeof useConnectionForm>["form"]

export function useConnectionForm(
  connector: () => ConnectorPublic | null | undefined,
) {
  const schema = z
    .object({
      name: z.string().min(1, { message: "Name is required" }),
      driver: z.enum(driverIds),
      endpoint: z.string(),
      region: z.string(),
      accessKey: z.string(),
      host: z.string(),
      port: z.coerce
        .number()
        .int()
        .min(1, { message: "Port must be between 1 and 65535" })
        .max(65535, { message: "Port must be between 1 and 65535" }),
      database: z.string(),
      username: z.string(),
      sslmode: z.string().max(32).optional(),
      password: z.string().optional(),
      path: z.string(),
    })
    .superRefine((values, ctx) => {
      if (values.driver === "kafka") {
        if (
          !values.endpoint.split(",").every((item) => {
            const match = /^[a-zA-Z0-9][a-zA-Z0-9.-]*:([0-9]{1,5})$/.exec(
              item.trim(),
            )
            return match && Number(match[1]) > 0 && Number(match[1]) <= 65535
          })
        )
          ctx.addIssue({
            code: "custom",
            path: ["endpoint"],
            message: "Enter one or more host:port pairs",
          })
        const saved = connector()
        const reuse =
          saved?.has_password &&
          saved.endpoint === values.endpoint.trim() &&
          saved.username === values.username.trim() &&
          saved.sslmode === values.sslmode
        if (
          values.sslmode !== "disable" &&
          values.sslmode !== "verify-full" &&
          (!values.username.trim() || (!values.password && !reuse))
        )
          ctx.addIssue({
            code: "custom",
            path: ["password"],
            message: "Enter the SASL username and password",
          })
        return
      }
      if (values.driver === "mongodb") {
        const uri = values.endpoint.trim()
        const saved = connector()
        if (
          !/^mongodb(?:\+srv)?:\/\/[^/@\s]+\/[^/?#\s]+(?:\?[^#\s]*)?$/.test(uri)
        )
          ctx.addIssue({
            code: "custom",
            path: ["endpoint"],
            message:
              "Include a database name and remove credentials from the URI",
          })
        const reuse =
          saved?.has_password &&
          saved.endpoint === uri &&
          saved.username === values.username.trim()
        if (
          !reuse &&
          (Boolean(values.username.trim()) !== Boolean(values.password) ||
            (saved?.has_password && !values.password))
        )
          ctx.addIssue({
            code: "custom",
            path: ["password"],
            message: "Enter both username and password for this database",
          })
        return
      }
      if (values.driver === "turso" || values.driver === "kubernetes") {
        if (!values.endpoint.trim())
          ctx.addIssue({
            code: "custom",
            path: ["endpoint"],
            message:
              values.driver === "turso"
                ? "Enter a database URL"
                : "Enter a ConfigMap URL",
          })
        if (
          !values.password &&
          (!connector()?.has_password ||
            values.endpoint.trim() !== connector()?.endpoint)
        )
          ctx.addIssue({
            code: "custom",
            path: ["password"],
            message:
              values.driver === "turso"
                ? "Enter the database auth token for this URL"
                : "Enter the Kubernetes bearer token for this URL",
          })
        return
      }
      if (values.driver === "s3") {
        if (!/^https?:\/\/[^/?#@\s]+\/?$/i.test(values.endpoint.trim()))
          ctx.addIssue({
            code: "custom",
            path: ["endpoint"],
            message: "Enter an HTTP or HTTPS endpoint without a path",
          })
        if (!values.accessKey.trim())
          ctx.addIssue({
            code: "custom",
            path: ["accessKey"],
            message: "Access key ID is required",
          })
        if (
          !values.password &&
          (!connector()?.has_password ||
            values.endpoint.trim() !== connector()?.endpoint)
        )
          ctx.addIssue({
            code: "custom",
            path: ["password"],
            message: "Enter the secret key for this endpoint",
          })
        return
      }
      if (isServer(values.driver)) {
        if (!values.host.trim()) {
          ctx.addIssue({
            code: "custom",
            path: ["host"],
            message: "Host is required",
          })
        }
        if (values.driver === "redis") {
          if (
            !/^[0-9]{1,10}$/.test(values.database.trim()) ||
            Number(values.database) > 2147483647
          )
            ctx.addIssue({
              code: "custom",
              path: ["database"],
              message: "Enter a non-negative database index",
            })
          return
        }
        if (!values.database.trim()) {
          ctx.addIssue({
            code: "custom",
            path: ["database"],
            message: "Database is required",
          })
        }
        if (!values.username.trim()) {
          ctx.addIssue({
            code: "custom",
            path: ["username"],
            message: "Username is required",
          })
        }
        return
      }
      if (!values.path.trim()) {
        ctx.addIssue({
          code: "custom",
          path: ["path"],
          message: "Database file is required",
        })
      }
    })

  const form = useZodForm(schema, initialValues(connector()))
  const driverSpec = computed(() => drivers[form.values.driver])
  const choices = computed(() =>
    driverIds.filter(
      (id) =>
        !connector() || connector()?.driver === id || !drivers[id].fixedDriver,
    ),
  )
  function reset() {
    form.reset(initialValues(connector()))
  }
  function portFor(driver: ConnectorDriver, tls: string) {
    const spec = drivers[driver]
    return String(
      (tls === "verify-full" ? spec.tlsPort : null) ?? spec.port ?? 5432,
    )
  }
  watch(
    () => form.values.sslmode,
    (tls, previous) => {
      const driver = form.values.driver
      if (
        drivers[driver].tlsPort &&
        form.values.port === portFor(driver, previous)
      )
        form.values.port = portFor(driver, tls)
    },
  )
  function changeDriver(event: Event) {
    const driver = (event.target as HTMLSelectElement).value as ConnectorDriver
    if (
      driver === "kubernetes" ||
      driver === "kafka" ||
      driver === "turso" ||
      driver === "mongodb"
    )
      form.values.endpoint = ""
    if (driver === "s3") form.values.endpoint = "http://127.0.0.1:9000"
    form.values.database = driver === "redis" ? "0" : ""
    form.values.port = portFor(driver, "")
    form.values.sslmode = driver === "kafka" ? "verify-full" : ""
    form.values.username = driver === "postgres" ? "postgres" : ""
    form.values.password = ""
    form.clearErrors()
  }
  function buildConnectionFields() {
    const driver = form.values.driver
    if (driver === "kafka")
      return {
        driver,
        endpoint: form.values.endpoint.trim(),
        username: form.values.username.trim() || null,
        sslmode: form.values.sslmode,
      }
    if (driver === "mongodb")
      return {
        driver,
        endpoint: form.values.endpoint.trim(),
        username: form.values.username.trim() || null,
      }
    if (driver === "turso" || driver === "kubernetes")
      return { driver, endpoint: form.values.endpoint.trim() }
    if (driver === "s3")
      return {
        driver,
        endpoint: form.values.endpoint.trim(),
        region: form.values.region.trim() || "us-east-1",
        access_key_id: form.values.accessKey.trim(),
      }
    if (isServer(driver)) {
      return {
        driver,
        host: form.values.host.trim(),
        port: Number(form.values.port),
        database: form.values.database.trim(),
        username: form.values.username.trim(),
        sslmode: form.values.sslmode?.trim() || null,
        path: null,
      }
    }
    return {
      driver,
      host: null,
      port: null,
      database: null,
      username: null,
      sslmode: null,
      path: form.values.path.trim(),
    }
  }

  function fields() {
    const password =
      driverSpec.value.form === "file" ? "" : form.values.password
    return { ...buildConnectionFields(), ...(password ? { password } : {}) }
  }
  return { form, reset, choices, driverSpec, changeDriver, fields }
}
