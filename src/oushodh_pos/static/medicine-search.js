// The search box, a combobox. It asks this server (GET /search), never the API.
// It puts the picked uuid in the hidden field and sends a "pick" event with the row.
const HINT = "Type at least 3 letters of a brand or generic name.";

for (const box of document.querySelectorAll("[data-medicine-search]")) attach(box);

function attach(box) {
  const input = box.querySelector("[role=combobox]");
  const uuid = box.querySelector("[type=hidden]");
  const list = box.querySelector("[role=listbox]");
  const status = box.querySelector("[role=status]");
  let rows = [];
  let active = -1;
  let timer;
  let request;

  status.textContent = uuid.value ? `Picked ${input.value}.` : HINT;

  function close(message) {
    clearTimeout(timer);
    request?.abort();
    show([]);
    status.textContent = message;
  }

  function show(items) {
    rows = items;
    list.replaceChildren(...items.map(option));
    list.hidden = items.length === 0;
    input.setAttribute("aria-expanded", String(items.length > 0));
    mark(-1);
  }

  function option(row, i) {
    const li = document.createElement("li");
    li.id = `${list.id}-${i}`;
    li.role = "option";
    const name = document.createElement("strong");
    name.textContent = row.product_name;
    const more = document.createElement("span");
    more.textContent = [row.generic_name, row.manufacturer, row.sku && `SKU ${row.sku}`].filter(Boolean).join(", ");
    li.append(name, more);
    li.addEventListener("click", () => pick(row));
    return li;
  }

  function mark(i) {
    active = i;
    [...list.children].forEach((li, n) => li.setAttribute("aria-selected", String(n === i)));
    if (i < 0) return input.removeAttribute("aria-activedescendant");
    input.setAttribute("aria-activedescendant", list.children[i].id);
    list.children[i].scrollIntoView({ block: "nearest" });
  }

  function pick(row) {
    input.value = row.product_name;
    uuid.value = row.uuid;
    close(`Picked ${row.product_name}.`);
    box.dispatchEvent(new CustomEvent("pick", { detail: row }));
  }

  async function search(q) {
    const controller = new AbortController();
    request = controller;
    try {
      const res = await fetch(`/search?q=${encodeURIComponent(q)}`, { signal: controller.signal });
      const body = await res.json();
      if (!res.ok) return close(body.error);
      show(body.items);
      status.textContent = body.items.length
        ? `${body.items.length} shown. Use the arrow keys, then Enter.`
        : "No medicine matches this name.";
    } catch {
      if (!controller.signal.aborted) close("Search is not available right now.");
    }
  }

  input.addEventListener("input", () => {
    uuid.value = "";
    const q = input.value.trim();
    close(q.length < 3 ? HINT : "Searching");
    if (q.length >= 3) timer = setTimeout(search, 250, q);
  });

  input.addEventListener("keydown", (event) => {
    // While an input method composes a letter (Bangla), Enter belongs to it.
    if (rows.length === 0 || event.isComposing) return;
    if (event.key === "ArrowDown") mark((active + 1) % rows.length);
    else if (event.key === "ArrowUp") mark(active <= 0 ? rows.length - 1 : active - 1);
    else if (event.key === "Escape") close("List closed.");
    else if (event.key !== "Enter") return;
    else if (rows[active]) pick(rows[active]);
    event.preventDefault();
  });

  // Keeps the focus in the field, so its blur does not close the list before the click.
  list.addEventListener("mousedown", (event) => event.preventDefault());
  input.addEventListener("blur", () => rows.length > 0 && close("List closed."));
}
