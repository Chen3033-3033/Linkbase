function node(tag, text, cls) {
  const el = document.createElement(tag);
  if (text != null) el.textContent = text;
  if (cls) el.className = cls;
  return el;
}

function button(text, click, cls) {
  const el = node("button", text, cls);
  el.type = "button";
  el.onclick = click;
  return el;
}

function check(label, checked, update) {
  const el = node("input");
  el.type = "checkbox";
  el.setAttribute("aria-label", label);
  el.checked = checked;
  el.onchange = () => update(el.checked);
  return el;
}

function select(label, options, value, update) {
  const el = node("select");
  el.setAttribute("aria-label", label);
  for (const [id, text] of options) el.add(new Option(text, id));
  el.value = value;
  el.onchange = () => update(el.value);
  return el;
}

export function encode(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({name: file.name, data: reader.result.split(",")[1]});
    reader.onerror = () => reject(new Error("無法讀取 " + file.name));
    reader.readAsDataURL(file);
  });
}

const primary = sheet => sheet.columns.filter(column => sheet.checked.has(column));
const origin = s => s.sheet ? s.file + " ／ " + s.sheet : s.file;
const segments = new Intl.Segmenter();
function compactName(text) {
  if (text.length <= 36) return text;
  const chars = Array.from(segments.segment(text), part => part.segment);
  return chars.length <= 36 ? text : chars.slice(0, 15).join("") + "…" + chars.slice(-18).join("");
}

export function openImport({api, onSuccess}) {
  const dialog = node("dialog", null, "db-import");
  dialog.setAttribute("aria-labelledby", "import-heading");
  const heading = node("h2");
  heading.id = "import-heading";
  heading.tabIndex = -1;
  const main = node("div", null, "imp-body");
  const feedback = node("p", null, "imp-feedback");
  feedback.setAttribute("role", "alert");
  feedback.tabIndex = -1;
  const footer = node("footer");
  const cancel = button("取消", () => dialog.close());
  const back = button("上一步", () => show(step - 1));
  const next = button("", advance, "imp-primary");
  footer.append(cancel, back, next);
  dialog.append(heading, main, feedback, footer);
  document.body.append(dialog);
  dialog.onclose = () => dialog.remove();
  dialog.oncancel = e => { if (step === 3 && next.disabled) e.preventDefault(); };

  let step = 1, files = [], encoded, sheets = [], existing = [];
  const selected = () => sheets.filter(s => s.enabled);
  const picker = node("input");
  picker.type = "file";
  picker.multiple = true;
  picker.accept = ".csv,.tsv,.xlsx";
  picker.setAttribute("aria-label", "選擇 CSV、TSV 或 Excel 檔案");
  picker.title = "選擇 CSV、TSV 或 Excel 檔案";
  const choose = node("label", null, "imp-picker");
  const pickLabel = node("span", "選擇檔案");
  const count = node("span", "尚未選取檔案");
  count.setAttribute("role", "status");
  choose.append(pickLabel, count, picker);
  const fileList = node("ul", null, "imp-files");
  picker.onchange = () => {
    const previousCount = files.length;
    feedback.textContent = "";
    for (const file of picker.files) {
      if (files.some(f => f.name === file.name)) {
        feedback.textContent = file.name + " 已在清單中。如要取代，請先移除原檔。";
      } else {
        files.push(file);
      }
    }
    picker.value = "";
    if (files.length !== previousCount) renderFiles();
  };

  function renderFiles() {
    encoded = null;
    pickLabel.textContent = files.length ? "加入檔案" : "選擇檔案";
    count.textContent = files.length ? "已選 " + files.length + " 個檔案" : "尚未選取檔案";
    next.disabled = !files.length;
    sheets = sheets.filter(s => files.some(f => f.name === s.file));
    fileList.replaceChildren();
    files.forEach((file, index) => {
      const row = node("li");
      const remove = button("移除", () => {
        files.splice(index, 1);
        feedback.textContent = "";
        renderFiles();
        picker.focus();
      });
      remove.setAttribute("aria-label", "移除 " + file.name);
      const filename = node("span", file.name);
      filename.dir = "auto";
      row.append(filename, remove);
      fileList.append(row);
    });
  }

  async function preview() {
    if (encoded) return;
    if (files.reduce((sum, f) => sum + 4 * Math.ceil(f.size / 3), 0) >= 32 * 1024 ** 2)
      throw new Error("超過單次傳輸限制。請將檔案分批選取，每批小於 24 MiB。");
    const uploads = await Promise.all(files.map(encode));
    if (!dialog.open) return;
    const data = await api("/api/preview", {files: uploads});
    // 回上一步補檔案時，保留原有工作表的選項與外鍵參照。
    existing = data.existing.map(p => existing.find(old => old.name === p.name) || p);
    sheets = data.sheets.map(s => sheets.find(old => old.file === s.file && old.sheet === s.sheet) || ({
      ...s, enabled: !s.error, name: s.sheet || s.file.replace(/\.(csv|tsv)$/i, ""),
      checked: new Set(), types: Object.fromEntries((s.columns || []).map(c => [c, "TEXT"])),
      links: []
    }));
    encoded = uploads;
  }

  function configure() {
    const layout = node("div", null, "imp-layout");
    const sources = node("div", null, "imp-sources");
    const editor = node("div", null, "imp-editor");
    const infer = button("推斷主鍵與外鍵", async () => {
      if (sheets.some(s => s.checked.size || s.links.length) && !confirm("要用推斷結果取代本批的主鍵與外鍵設定嗎？")) return;
      main.inert = next.disabled = back.disabled = true;
      feedback.textContent = "正在比對整批檔案…";
      try {
        const {tables} = await api("/api/infer", {files: encoded});
        if (!dialog.open) return;
        const targets = new Map(tables.map(t => [t.name, sheets.find(s => s.file === t.file && s.sheet === t.sheet)]));
        for (const t of tables) {
          const sheet = targets.get(t.name);
          sheet.checked = new Set(t.primary_key);
          sheet.links = (t.foreign_keys || []).map(f => ({
            parent: targets.get(f.table), mapping: new Map(f.references.map((r,i) => [r,f.columns[i]]))
          }));
        }
        activate(selected()[0] || sheets[0]);
        feedback.textContent = "已填入候選鍵，請核對各表的主鍵、關聯與欄位型別。";
      } catch (error) {
        feedback.textContent = error.message + "。仍可手動設定。";
      } finally {
        main.inert = next.disabled = back.disabled = false;
      }
    });
    main.append(infer);
    layout.append(sources, editor);
    main.append(node("p", "勾選要匯入的來源，按名稱設定各表。主鍵可選多欄，每組值須唯一且不可留空。"), layout);
    sources.setAttribute("role", "group");
    sources.setAttribute("aria-label", "匯入來源");
    function activate(sheet) {
      for (const [i, btn] of sources.querySelectorAll("button").entries())
        btn.setAttribute("aria-pressed", String(sheets[i] === sheet));
      editor.replaceChildren();
      if (sheet.error) {
        editor.append(node("p", sheet.error, "imp-error"));
        return;
      }
      if (!sheet.enabled) {
        editor.append(node("p", "此來源不會匯入。勾選檔名旁的方塊，即可繼續設定。", "imp-note"));
        return;
      }
      const label = node("label", "資料表名稱");
      const name = node("input");
      name.type = "text";
      name.value = sheet.name;
      name.oninput = () => { sheet.name = name.value.trim(); };
      label.append(name);
      editor.append(label, sheet.rows.length
        ? node("p", "預覽最多三筆。鍵值請用文字或整數。保留開頭的 0 請選文字。")
        : node("p", "這個來源只有標題列，匯入後會建立空表。", "imp-note"));
      const pane = node("div", null, "imp-sample");
      pane.tabIndex = 0;
      pane.setAttribute("role", "region");
      pane.setAttribute("aria-label", "欄位設定與資料預覽");
      const table = node("table");
      const titles = table.createTHead().insertRow();
      const examples = sheet.rows.map((_, i) => "第 " + (i + 1) + " 筆");
      for (const h of ["主鍵", "欄位", "型別", ...examples])
        titles.append(node("th", h));
      const body = table.createTBody();
      const kinds = [["TEXT", "文字"], ["INTEGER", "整數"], ["REAL", "實數"]];
      sheet.columns.forEach((column, index) => {
        const tr = body.insertRow();
        tr.insertCell().append(check(column + " 設為主鍵", sheet.checked.has(column), on => {
          if (on) sheet.checked.add(column);
          else sheet.checked.delete(column);
        }));
        tr.insertCell().textContent = column;
        tr.insertCell().append(select(column + " 型別", kinds, sheet.types[column], value => {
          sheet.types[column] = value;
        }));
        sheet.rows.forEach((row, i) => {
          const cell = tr.insertCell();
          cell.dataset.example = examples[i];
          const value = row[index];
          const span = node("span", value || "空值", value ? "" : "imp-null");
          span.dir = "auto";
          cell.append(span);
        });
      });
      pane.append(table);
      editor.append(pane);
      relationships(sheet, editor);
    }
    for (const s of sheets) {
      const row = node("div");
      const toggle = check("匯入 " + origin(s), s.enabled, on => {
        s.enabled = on;
        activate(s);
      });
      toggle.disabled = !!s.error;
      const suffix = s.error ? "（無法匯入）" : "";
      const source = button(origin({...s, file: compactName(s.file)}) + suffix, () => activate(s));
      source.title = origin(s);
      source.setAttribute("aria-label", origin(s) + suffix);
      row.append(toggle, source);
      sources.append(row);
    }
    activate(selected()[0] || sheets[0]);
  }

  function relationships(sheet, editor) {
    const box = node("section", null, "imp-links");
    editor.append(box);
    const parents = [...selected().filter(p => p !== sheet && primary(p).length), ...existing];
    const options = parents.map((p, i) => [String(i), p.name + (p.file ? "（本批）" : "（正式庫）")]);
    const add = button("新增外鍵", () => {
      sheet.links.push({mapping: new Map()});
      render();
      box.querySelector("div:last-child select").focus();
    });
    function render() {
      const top = node("div");
      top.append(node("strong", "跨表關聯（選填）"), add);
      add.disabled = !parents.length;
      box.replaceChildren(top, node("p", parents.length
        ? "選擇父表並對應完整主鍵。同名欄位僅為建議，請確認編號代表同一對象、型別也一致。"
        : "先為其他表設定主鍵。未建立外鍵的表不會因同批匯入而自動關聯。"));
      sheet.links.forEach((link, i) => {
        const group = node("div", null, "imp-link");
        const index = parents.indexOf(link.parent);
        const parent = select("選擇父表 " + (i + 1), [["-1", "請選擇父表"], ...options], String(index), value => {
          link.parent = parents[Number(value)];
          link.mapping.clear();
          render();
          box.querySelectorAll(".imp-link")[i].querySelector("select").focus();
        });
        group.append(parent, button("移除外鍵", () => {
          sheet.links.splice(i, 1);
          render();
          add.focus();
        }));
        if (index >= 0) {
          const p = link.parent;
          for (const ref of p.primary_key || primary(p)) {
            const label = node("label", "對應 " + p.name + "." + ref + " (" + p.types[ref] + ")");
            const suggest = sheet.columns.includes(ref) && !sheet.checked.has(ref)
              && !/^(id|key|編號|代碼|序號)$/i.test(ref.trim());
            if (!link.mapping.has(ref)) link.mapping.set(ref, suggest ? ref : "");
            label.append(select(label.textContent, [["", "選擇本表欄位"], ...sheet.columns.map(c => [c, c])],
              link.mapping.get(ref), value => link.mapping.set(ref, value)));
            group.append(label);
          }
        }
        box.append(group);
      });
    }
    render();
  }

  function plan() {
    const chosen = selected();
    if (!chosen.length) throw new Error("請勾選至少一張資料表。");
    const names = new Set(existing.map(s => s.name));
    return chosen.map(s => {
      if (!s.name || names.has(s.name)) throw new Error(origin(s) + " 的表名空白或已被使用，請更名。");
      names.add(s.name);
      const primary_key = primary(s);
      if (!primary_key.length) throw new Error("請在「" + s.name + "」勾選主鍵欄位。");
      if (primary_key.some(c => s.types[c] === "REAL"))
        throw new Error("「" + s.name + "」的主鍵不可用實數，請選文字或整數以免編號失真。");
      const foreign_keys = s.links.map(({parent, mapping}) => {
        if (!parent || !(parent.file ? chosen : existing).includes(parent))
          throw new Error("請在「" + s.name + "」重新選擇父表或移除該外鍵。");
        const references = parent.primary_key || primary(parent);
        if (!references.length) throw new Error("請為「" + parent.name + "」重新指定主鍵。");
        const columns = references.map(c => mapping.get(c));
        if (!columns.every(Boolean) || new Set(columns).size !== columns.length)
          throw new Error("「" + s.name + "」須以不同欄位對應「" + parent.name + "」的完整主鍵。");
        if (columns.some(c => s.types[c] === "REAL"))
          throw new Error("「" + s.name + "」的外鍵不可用實數，請選文字或整數以免編號失真。");
        if (columns.some((c, i) => s.types[c] !== parent.types[references[i]]))
          throw new Error("「" + s.name + "」與「" + parent.name + "」的關聯欄位型別須一致。");
        return {columns, table: parent.name, references};
      });
      return {file: s.file, sheet: s.sheet, name: s.name, primary_key, types: s.types, foreign_keys};
    });
  }

  let tables;
  function show(page) {
    step = page;
    feedback.textContent = "";
    main.replaceChildren();
    heading.textContent = ["1 / 3　選擇檔案", "2 / 3　設定資料表", "3 / 3　確認匯入"][page - 1];
    next.textContent = ["預覽檔案", "核對設定", "確認匯入正式庫"][page - 1];
    next.disabled = page === 1 && !files.length;
    back.hidden = page === 1;
    if (page === 1) {
      main.append(node("strong", "匯入至「我的資料庫」"),
        node("p", "可分次選取 UTF-8 CSV、TSV 或 Excel（.xlsx），每批合計小於 24 MiB。第一列請填欄位名稱，公式請先貼上為值。"), choose, fileList);
    } else if (page === 2) {
      configure();
    } else {
      main.append(node("strong", "將在「我的資料庫」新增 " + tables.length + " 張資料表"),
        node("p", "確認後才會檢查全部資料並寫入目前選定的正式庫。不會覆寫既有資料，若任一筆失敗，整批都不會寫入。"));
      for (const t of tables) {
        const item = node("section", null, "imp-review");
        item.append(node("strong", t.name), node("p", origin(t) + " · 主鍵 " + t.primary_key.join("、")));
        for (const fk of t.foreign_keys)
          item.append(node("p", fk.columns.join("、") + " → " + fk.table + "（" + fk.references.join("、") + "）"));
        if (!t.foreign_keys.length && !tables.some(s => s.foreign_keys.some(f => f.table === t.name)))
          item.append(node("p", "這張表未與其他表建立外鍵關聯。", "imp-note"));
        main.append(item);
      }
    }
    main.scrollTop = 0;
    heading.focus();
  }

  async function advance() {
    const submitting = step === 3;
    main.inert = next.disabled = back.disabled = true;
    cancel.disabled = submitting;
    feedback.textContent = "";
    const label = next.textContent;
    next.textContent = submitting ? "正在匯入…" : "正在檢查…";
    main.setAttribute("aria-busy", "true");
    try {
      if (step === 1) await preview();
      else if (step === 2) tables = plan();
      else await api("/api/import", {files: encoded, tables, confirm: true});
    } catch (error) {
      const interrupted = ["TypeError", "TimeoutError", "AbortError"].includes(error.name);
      feedback.textContent = submitting && interrupted
        ? "未收到匯入結果。請先關閉視窗，重新整理「我的資料庫」並查看匯入清單，避免重複送出。"
        : error.message;
      feedback.focus();
      return;
    } finally {
      next.textContent = label;
      main.removeAttribute("aria-busy");
      main.inert = next.disabled = back.disabled = cancel.disabled = false;
    }
    if (!dialog.open) return;
    if (submitting) {
      dialog.close();
      onSuccess();
    } else show(step + 1);
  }

  dialog.showModal();
  show(1);
}
