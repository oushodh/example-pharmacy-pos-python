// The counter page. It uses this server's own routes only, and builds every element with textContent.
const $ = (id) => document.getElementById(id);
const lines = new Map();
let picked;

const money = (amount, currency = "BDT") =>
  `${amount.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 4 })} ${currency}`;

function el(tag, text, props = {}) {
  const node = Object.assign(document.createElement(tag), props);
  if (text !== null) node.textContent = text;
  return node;
}

/** Calls this server. An error carries the text to show. */
async function call(path, body) {
  const init = body && { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) };
  const res = await fetch(path, init).catch(() => null);
  const answer = await res?.json().catch(() => null);
  if (!res?.ok) throw new Error(answer?.error ?? "The server does not answer. Try again.");
  return answer;
}

async function drawStock() {
  const { items, has_key } = await call("/items");
  $("no-key").hidden = has_key;
  $("stock-list").replaceChildren(
    ...items.map((item) => {
      const li = el("li", null);
      li.append(
        el("button", item.name, { type: "button", className: "plain", onclick: () => open(item.sku) }),
        el("span", money(item.price)),
        el("span", item.stock > 0 ? `${item.stock} in stock` : "Out of stock", { className: "quiet" }),
      );
      return li;
    }),
  );
}

function priceRows({ currency, unit, sizes, strip, packs }) {
  const row = (label, p) => {
    const li = el("li", null);
    const source = p.source === "dgda" ? "DGDA price list" : "another source";
    li.append(el("span", label), el("span", money(p.amount, currency)), el("span", `Source: ${source}`, { className: "quiet" }));
    return li;
  };
  return [
    ...(unit ? [row("One unit", unit)] : []),
    ...sizes.map((p) => row(p.size ? `One unit, ${p.size}` : "One unit", p)),
    ...(strip ? [row(strip.units ? `Strip of ${strip.units}` : "Strip", strip)] : []),
    ...packs.map((p) => row(p.label, p)),
  ];
}

/** Shows one stock item. Our own fields always show; the medicine details only when the API answered. */
async function open(sku) {
  $("add").hidden = true;
  const box = $("details");
  let answer;
  try {
    answer = await call(`/items/${encodeURIComponent(sku)}`);
  } catch (error) {
    box.replaceChildren(el("p", error.message, { className: "error" }));
    box.hidden = false;
    return;
  }

  const { item, details } = answer;
  const facts = el("dl", null, { className: "facts" });
  // A field with no value is left out, never shown as 0.
  for (const [name, value] of [
    ["Our price", money(item.price)],
    ["Stock", item.stock > 0 ? String(item.stock) : "Out of stock"],
    ["SKU", item.sku],
    ["Medicine", details?.product_name],
    ["Generic name", details?.generic_name],
    ["Strength", details?.strength],
    ["Dosage form", details?.dosage_form],
    ["Manufacturer", details?.manufacturer],
  ]) {
    if (!value) continue;
    const row = el("div", null);
    row.append(el("dt", name), el("dd", value));
    facts.append(row);
  }

  const title = el("h2", item.name, { tabIndex: -1 });
  const parts = [title, facts];
  if (item.oushodh_uuid && !details) parts.push(el("p", "Medicine details are not available right now.", { className: "notice" }));
  const prices = details ? priceRows(details.prices) : [];
  if (prices.length) {
    const list = el("ul", null, { className: "rows" });
    list.append(...prices);
    parts.push(el("h3", "MRP"), list);
  }
  const buttons = el("p", null);
  buttons.append(
    el("button", "Add to this sale", { type: "button", disabled: item.stock < 1, onclick: () => addLine(item) }),
    " ",
    el("button", "Close", { type: "button", className: "second", onclick: () => (box.hidden = true) }),
  );
  box.replaceChildren(...parts, buttons);
  box.hidden = false;
  title.focus();
}

function addLine(item) {
  const line = lines.get(item.sku) ?? { item, qty: 0 };
  line.qty = Math.min(line.qty + 1, item.stock);
  lines.set(item.sku, line);
  drawSale();
}

function drawTotal() {
  const total = [...lines.values()].reduce((sum, { item, qty }) => sum + item.price * qty, 0);
  $("total").textContent = lines.size ? `Total: ${money(Math.round(total * 100) / 100)}` : "Nothing is added yet.";
}

function drawSale() {
  $("message").textContent = "";
  $("sale").hidden = $("finish").hidden = lines.size === 0;
  $("sale").replaceChildren(
    ...[...lines].map(([sku, line]) => {
      const li = el("li", null);
      const qty = el("input", null, { type: "number", min: 1, max: line.item.stock, value: line.qty, ariaLabel: `Quantity of ${line.item.name}` });
      qty.onchange = () => {
        line.qty = Math.min(Math.max(1, Math.trunc(Number(qty.value)) || 1), line.item.stock);
        qty.value = line.qty;
        drawTotal();
      };
      const remove = el("button", "Remove", { type: "button", className: "second", ariaLabel: `Remove ${line.item.name}` });
      remove.onclick = () => (lines.delete(sku), drawSale());
      li.append(el("span", `${line.item.name}, ${money(line.item.price)}`), qty, remove);
      return li;
    }),
  );
  drawTotal();
}

$("search").addEventListener("pick", ({ detail: medicine }) => {
  if (medicine.sku) return open(medicine.sku);
  picked = medicine.uuid;
  $("details").hidden = true;
  $("add").reset();
  $("add-error").textContent = "";
  $("add-title").textContent = `Not in your stock: ${medicine.product_name}`;
  $("add").hidden = false;
  $("name").focus();
});

$("add").addEventListener("submit", async (event) => {
  event.preventDefault();
  const number = (id) => ($(id).value.trim() === "" ? null : Number($(id).value));
  try {
    const { item } = await call("/items", {
      sku: $("sku").value.trim(),
      name: $("name").value,
      price: number("price"),
      stock: number("stock"),
      oushodh_uuid: picked,
    });
    await drawStock();
    await open(item.sku);
  } catch (error) {
    $("add-error").textContent = error.message;
  }
});

$("finish").addEventListener("click", async () => {
  $("finish").disabled = true;
  try {
    const sale = await call("/sales", { lines: [...lines].map(([sku, { qty }]) => ({ sku, qty })) });
    lines.clear();
    drawSale();
    $("details").hidden = true;
    $("message").textContent = `Sale ${sale.id} is saved: ${money(sale.total)}.`;
    await drawStock();
  } catch (error) {
    $("message").textContent = error.message;
  } finally {
    $("finish").disabled = false;
  }
});

drawStock().catch((error) => ($("message").textContent = error.message));
