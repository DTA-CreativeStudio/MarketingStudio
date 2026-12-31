const [, , revisionId, key] = process.argv;
async function request(path: string, body?: object) {
  const res = await fetch(
    "http://127.0.0.1:" +
      Number(process.env.STUDIO_PORT || 8031) +
      "/v1/developer/" +
      path,
    {
      method: body ? "POST" : "GET",
      redirect: "error",
      headers: {
        "Content-Type": "application/json",
        Authorization: "Bearer " + process.env.STUDIO_TOKEN,
        "Idempotency-Key": key,
        "Studio-Version": "v1",
      },
      body: JSON.stringify(body),
    },
  );
  if (!res.ok) throw Error(String(res.status));
  return res.json();
}
async function example() {
  console.log(await request("campaigns", { name: "Sample draft" }));
  const job = await request("renders", { revisionId });
  console.log(await request("renders?id=" + job.id));
}
example();
