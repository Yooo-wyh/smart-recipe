"use strict";

const ACTIVITY_OPTIONS = [
  ["sedentary", "久坐少动"],
  ["light", "轻度活动"],
  ["moderate", "中度活动"],
  ["active", "高强度"],
  ["very_active", "极高强度"],
];

const QUICK_INGREDIENTS = [
  "番茄", "鸡蛋", "土豆", "青椒", "鸡胸肉", "豆腐",
  "菠菜", "胡萝卜", "香菇", "牛肉", "西兰花", "黄瓜",
];

const QUICK_PLANNED = [
  "鲈鱼", "大米", "燕麦", "牛奶", "西兰花", "鸡胸肉",
  "豆腐", "香菇", "苹果", "酸奶", "排骨", "胡萝卜",
];

const QUICK_PANTRY = [
  "大米", "面粉", "面条", "小米", "燕麦片", "鸡蛋", "牛奶", "苹果", "香蕉",
];

const LOADING_TIPS = [
  "分析家庭成员营养目标…",
  "汇总冰箱与计划购买食材…",
  "搭配三餐荤素比例…",
  "核对每位成员的过敏原与忌口…",
  "估算热量与营养素…",
  "按类别整理购物清单…",
];

const state = {
  families: [],
  currentFamilyId: null,
  ingredients: [],
  planned_ingredients: [],
  pantry_ingredients: [],
  result: null,
  history: [],
  editingFamilyId: null,
  shoppingChecked: new Set(),
  shoppingTotal: 0,
  activeTab: "recipe",
  toastTimer: null,
  loadingTimer: null,
  progressTimer: null,
  streaming: false,
  abortController: null,
  cancelled: false,
  lastFocused: null,
};

/* ---------- 基础工具 ---------- */

function formatElapsed(ms) {
  const value = Number(ms);
  if (!isFinite(value) || value < 0) return "";
  return value < 1000 ? Math.round(value) + " ms" : (value / 1000).toFixed(1) + " s";
}

function esc(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmt(value, digits) {
  const number = Number(value);
  if (!isFinite(number)) return "0";
  const d = digits == null ? 0 : digits;
  return number.toFixed(d).replace(/\.0$/, "");
}

function nutrientText(value, digits, unit) {
  if (value == null || !isFinite(Number(value))) return "—";
  return fmt(value, digits) + " " + unit;
}

function splitList(text) {
  return String(text || "")
    .split(/[,，、;；\s]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function formatDate(value) {
  return value ? String(value).slice(5, 16) : "";
}

async function api(path, options) {
  const opts = Object.assign({ headers: { "Content-Type": "application/json" } }, options || {});
  let response;
  try {
    response = await fetch(path, opts);
  } catch (error) {
    throw new Error("无法连接后端服务，请确认 Flask 已启动。");
  }
  let payload;
  try {
    payload = await response.json();
  } catch (error) {
    throw new Error("服务返回异常（HTTP " + response.status + "）。");
  }
  if (!payload.ok) {
    const error = payload.error || {};
    const message = error.message || "请求失败，请稍后重试。";
    throw Object.assign(new Error(message), { code: error.code, status: response.status });
  }
  return payload.data;
}

function toast(message, type, duration) {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.className = "toast " + (type || "info");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(function () {
    el.classList.add("hidden");
  }, duration || 3600);
}

function currentFamily() {
  return state.families.find((item) => item.id === state.currentFamilyId) || null;
}

/* ---------- 初始化 ---------- */

document.addEventListener("DOMContentLoaded", function () {
  bindEvents();
  activateTab(state.activeTab);
  loadIngredients();
  loadPlanned();
  loadPantry();
  renderQuickIngredients();
  renderQuickPlanned();
  renderQuickPantry();
  renderIngredients();
  renderPlanned();
  renderPantry();
  init();
});

async function init() {
  try {
    const health = await api("/api/health");
    updateModeBadge(health);
  } catch (error) {
    const badge = document.getElementById("modeBadge");
    badge.textContent = "后端未连接";
    badge.className = "mode-badge";
    toast(error.message, "error", 6000);
  }
  try {
    await loadFamilies(null);
  } catch (error) {
    toast(error.message, "error", 6000);
  }
}

function updateModeBadge(health) {
  const badge = document.getElementById("modeBadge");
  if (health.demo_mode) {
    badge.textContent = "演示模式（未配置 API Key）";
    badge.className = "mode-badge demo";
    badge.title = "在 .env 中配置 LLM_API_KEY 后将调用 " + (health.model || "DeepSeek") + " 实时生成";
  } else {
    badge.textContent = "已连接 " + (health.model || "DeepSeek");
    badge.className = "mode-badge live";
    badge.title = "当前使用大模型实时生成食谱";
  }
}

/* ---------- 家庭档案 ---------- */

async function loadFamilies(preferredId) {
  state.families = await api("/api/families");
  let candidate = preferredId;
  if (candidate == null) candidate = state.currentFamilyId;
  if (candidate == null) {
    const stored = Number(localStorage.getItem("sr_current_family"));
    candidate = isFinite(stored) && stored > 0 ? stored : null;
  }
  const exists = state.families.some((family) => family.id === candidate);
  if (!exists) candidate = state.families.length ? state.families[0].id : null;
  state.currentFamilyId = candidate;
  persistCurrentFamily();
  renderFamilySelect();
  renderFamilySummary();
  await loadHistory();
}

function persistCurrentFamily() {
  try {
    if (state.currentFamilyId) {
      localStorage.setItem("sr_current_family", String(state.currentFamilyId));
    } else {
      localStorage.removeItem("sr_current_family");
    }
  } catch (error) {
    /* localStorage 不可用时忽略 */
  }
}

function renderFamilySelect() {
  const select = document.getElementById("familySelect");
  if (!state.families.length) {
    select.innerHTML = '<option value="">尚未创建家庭档案</option>';
    select.disabled = true;
    return;
  }
  select.disabled = false;
  select.innerHTML = state.families
    .map(function (family) {
      const selected = family.id === state.currentFamilyId ? " selected" : "";
      return '<option value="' + family.id + '"' + selected + ">" + esc(family.name) + "</option>";
    })
    .join("");
}

function renderFamilySummary() {
  const box = document.getElementById("familySummary");
  const family = currentFamily();
  if (!family) {
    box.innerHTML =
      '<div class="family-empty"><span>创建档案后即可计算营养目标</span>' +
      '<button class="link-btn" type="button" id="inlineCreateFamily">去创建</button></div>';
    const btn = document.getElementById("inlineCreateFamily");
    if (btn) btn.addEventListener("click", function () { openFamilyModal(null); });
    return;
  }
  const chips = [];
  const allAllergies = [];
  const allDislikes = [];
  const allConditions = [];
  const tastes = [];
  family.members.forEach(function (member) {
    chips.push('<span class="mini-chip">' + esc(member.name) + " · " + esc(member.age) + " 岁</span>");
    (member.allergies || []).forEach(function (a) { if (allAllergies.indexOf(a) === -1) allAllergies.push(a); });
    (member.dislikes || []).forEach(function (d) { if (allDislikes.indexOf(d) === -1) allDislikes.push(d); });
    (member.conditions || []).forEach(function (c) { if (allConditions.indexOf(c) === -1) allConditions.push(c); });
    const taste = member.taste;
    if (taste && taste !== "不限" && tastes.indexOf(taste) === -1) tastes.push(taste);
  });
  tastes.forEach(function (t) { chips.push('<span class="mini-chip">口味 ' + esc(t) + "</span>"); });
  allConditions.forEach(function (item) {
    chips.push('<span class="mini-chip warn">' + esc(item) + "</span>");
  });
  allAllergies.forEach(function (item) {
    chips.push('<span class="mini-chip danger">过敏 ' + esc(item) + "</span>");
  });
  allDislikes.forEach(function (item) {
    chips.push('<span class="mini-chip">忌口 ' + esc(item) + "</span>");
  });
  box.innerHTML = chips.join("") || '<span class="mini-chip">未填写饮食偏好</span>';
}

/* ---------- 食材 ---------- */

function loadIngredients() {
  try {
    const raw = JSON.parse(localStorage.getItem("sr_ingredients") || "[]");
    if (Array.isArray(raw)) {
      state.ingredients = raw
        .filter((item) => item && typeof item.name === "string" && item.name.trim())
        .slice(0, 30)
        .map((item) => ({ name: item.name.trim().slice(0, 40), amount: String(item.amount || "").slice(0, 30) }));
    }
  } catch (error) {
    state.ingredients = [];
  }
}

function saveIngredients() {
  try {
    localStorage.setItem("sr_ingredients", JSON.stringify(state.ingredients));
  } catch (error) {
    /* 忽略配额异常 */
  }
}

function renderIngredients() {
  const box = document.getElementById("ingredientList");
  box.innerHTML = state.ingredients
    .map(function (item, index) {
      return (
        '<span class="ingredient-tag">' +
        esc(item.name) +
        (item.amount ? '<span class="amount">' + esc(item.amount) + "</span>" : "") +
        '<button class="tag-remove" type="button" data-index="' + index + '" aria-label="移除 ' + esc(item.name) + '">✕</button>' +
        "</span>"
      );
    })
    .join("");
  document.getElementById("ingredientCount").textContent = state.ingredients.length + " 项";
  renderQuickIngredients();
}

function renderQuickIngredients() {
  const box = document.getElementById("quickIngredients");
  const names = state.ingredients.map((item) => item.name);
  box.innerHTML = QUICK_INGREDIENTS.map(function (name) {
    const added = names.indexOf(name) !== -1;
    return '<button type="button" class="chip' + (added ? " added" : "") + '" data-name="' + esc(name) + '">' + esc(name) + "</button>";
  }).join("");
}

function addIngredient(name, amount) {
  const cleanName = String(name || "").trim().slice(0, 40);
  if (!cleanName) {
    toast("请先填写食材名称。", "error", 2400);
    return false;
  }
  const cleanAmount = String(amount || "").trim().slice(0, 30) || "适量";
  const existing = state.ingredients.find((item) => item.name === cleanName);
  if (existing) {
    existing.amount = cleanAmount;
  } else {
    if (state.ingredients.length >= 30) {
      toast("最多添加 30 种食材。", "error", 2400);
      return false;
    }
    state.ingredients.push({ name: cleanName, amount: cleanAmount });
  }
  saveIngredients();
  renderIngredients();
  return true;
}

function removeIngredient(index) {
  state.ingredients.splice(index, 1);
  saveIngredients();
  renderIngredients();
}

async function parseIngredientSentence(text, target) {
  const value = String(text || "").trim();
  if (!value) {
    toast("请先输入一句话食材描述。", "error", 2400);
    return 0;
  }
  try {
    const data = await api("/api/ingredients/parse", {
      method: "POST",
      body: JSON.stringify({ text: value }),
    });
    const items = data.ingredients || [];
    if (!items.length) {
      toast("没有识别到已知食材，请换一种说法。", "error", 3000);
      return 0;
    }
    let added = 0;
    items.forEach(function (item) {
      const ok = target === "planned"
        ? addPlanned(item.name, item.amount)
        : addIngredient(item.name, item.amount);
      if (ok) added += 1;
    });
    toast("已识别 " + added + " 种食材。", "success", 2400);
    return added;
  } catch (error) {
    toast(error.message || "食材识别失败。", "error", 3200);
    return 0;
  }
}

/* ---------- 计划购买食材 ---------- */

function loadPlanned() {
  try {
    const raw = JSON.parse(localStorage.getItem("sr_planned") || "[]");
    if (Array.isArray(raw)) {
      state.planned_ingredients = raw
        .filter((item) => item && typeof item.name === "string" && item.name.trim())
        .slice(0, 50)
        .map((item) => ({ name: item.name.trim().slice(0, 40), amount: String(item.amount || "").slice(0, 30) }));
    }
  } catch (error) {
    state.planned_ingredients = [];
  }
}

function savePlanned() {
  try {
    localStorage.setItem("sr_planned", JSON.stringify(state.planned_ingredients));
  } catch (error) {
    /* 忽略配额异常 */
  }
}

function renderPlanned() {
  const box = document.getElementById("plannedList");
  box.innerHTML = state.planned_ingredients
    .map(function (item, index) {
      return (
        '<span class="ingredient-tag planned">' +
        esc(item.name) +
        (item.amount ? '<span class="amount">' + esc(item.amount) + "</span>" : "") +
        '<button class="tag-remove" type="button" data-planned-index="' + index + '" aria-label="移除 ' + esc(item.name) + '">✕</button>' +
        "</span>"
      );
    })
    .join("");
  document.getElementById("plannedCount").textContent = state.planned_ingredients.length + " 项";
  renderQuickPlanned();
}

function renderQuickPlanned() {
  const box = document.getElementById("quickPlanned");
  if (!box) return;
  const names = state.planned_ingredients.map((item) => item.name);
  box.innerHTML = QUICK_PLANNED.map(function (name) {
    const added = names.indexOf(name) !== -1;
    return '<button type="button" class="chip' + (added ? " added" : "") + '" data-planned-name="' + esc(name) + '">' + esc(name) + "</button>";
  }).join("");
}

function addPlanned(name, amount) {
  const cleanName = String(name || "").trim().slice(0, 40);
  if (!cleanName) {
    toast("请先填写计划购买的食材名称。", "error", 2400);
    return false;
  }
  const cleanAmount = String(amount || "").trim().slice(0, 30) || "适量";
  const existing = state.planned_ingredients.find((item) => item.name === cleanName);
  if (existing) {
    existing.amount = cleanAmount;
  } else {
    if (state.planned_ingredients.length >= 50) {
      toast("计划购买最多 50 种食材。", "error", 2400);
      return false;
    }
    state.planned_ingredients.push({ name: cleanName, amount: cleanAmount });
  }
  savePlanned();
  renderPlanned();
  return true;
}

function removePlanned(index) {
  state.planned_ingredients.splice(index, 1);
  savePlanned();
  renderPlanned();
}

/* ---------- 家中常备食材 ---------- */

function loadPantry() {
  try {
    const raw = localStorage.getItem("sr_pantry");
    if (raw === null) {
      state.pantry_ingredients = QUICK_PANTRY.map(function (name) {
        return { name: name, amount: "适量" };
      });
      savePantry();
      return;
    }
    const parsed = JSON.parse(raw || "[]");
    if (Array.isArray(parsed)) {
      state.pantry_ingredients = parsed
        .filter((item) => item && typeof item.name === "string" && item.name.trim())
        .slice(0, 50)
        .map((item) => ({ name: item.name.trim().slice(0, 40), amount: String(item.amount || "").slice(0, 30) }));
    }
  } catch (error) {
    state.pantry_ingredients = [];
  }
}

function savePantry() {
  try {
    localStorage.setItem("sr_pantry", JSON.stringify(state.pantry_ingredients));
  } catch (error) {
    /* 忽略配额异常 */
  }
}

function renderPantry() {
  const box = document.getElementById("pantryList");
  if (!box) return;
  box.innerHTML = state.pantry_ingredients
    .map(function (item, index) {
      return (
        '<span class="ingredient-tag pantry">' +
        esc(item.name) +
        (item.amount ? '<span class="amount">' + esc(item.amount) + "</span>" : "") +
        '<button class="tag-remove" type="button" data-pantry-index="' + index + '" aria-label="移除 ' + esc(item.name) + '">✕</button>' +
        "</span>"
      );
    })
    .join("");
  document.getElementById("pantryCount").textContent = state.pantry_ingredients.length + " 项";
  renderQuickPantry();
}

function renderQuickPantry() {
  const box = document.getElementById("quickPantry");
  if (!box) return;
  const names = state.pantry_ingredients.map((item) => item.name);
  box.innerHTML = QUICK_PANTRY.map(function (name) {
    const added = names.indexOf(name) !== -1;
    return '<button type="button" class="chip' + (added ? " added" : "") + '" data-pantry-name="' + esc(name) + '">' + esc(name) + "</button>";
  }).join("");
}

function addPantry(name, amount) {
  const cleanName = String(name || "").trim().slice(0, 40);
  if (!cleanName) {
    toast("请先填写家中常备食材名称。", "error", 2400);
    return false;
  }
  const cleanAmount = String(amount || "").trim().slice(0, 30) || "适量";
  const existing = state.pantry_ingredients.find((item) => item.name === cleanName);
  if (existing) {
    existing.amount = cleanAmount;
  } else {
    if (state.pantry_ingredients.length >= 50) {
      toast("家中常备最多 50 种食材。", "error", 2400);
      return false;
    }
    state.pantry_ingredients.push({ name: cleanName, amount: cleanAmount });
  }
  savePantry();
  renderPantry();
  return true;
}

function removePantry(index) {
  state.pantry_ingredients.splice(index, 1);
  savePantry();
  renderPantry();
}

/* ---------- 模态框 ---------- */

function openFamilyModal(family) {
  const modal = document.getElementById("familyModal");
  state.lastFocused = document.activeElement;
  state.editingFamilyId = family ? family.id : null;
  document.getElementById("familyModalTitle").textContent = family ? "编辑家庭档案" : "新建家庭档案";
  document.getElementById("familyName").value = family ? family.name : "";

  const rows = document.getElementById("memberRows");
  rows.innerHTML = "";
  if (family && family.members.length) {
    family.members.forEach(function (member) { rows.appendChild(buildMemberRow(member)); });
  } else {
    rows.appendChild(buildMemberRow(null));
  }

  document.getElementById("btnDeleteFamily").classList.toggle("hidden", !family);
  modal.classList.remove("hidden");
  modal.setAttribute("aria-hidden", "false");
  setTimeout(function () { document.getElementById("familyName").focus(); }, 50);
}

function closeFamilyModal() {
  const modal = document.getElementById("familyModal");
  modal.classList.add("hidden");
  modal.setAttribute("aria-hidden", "true");
  state.editingFamilyId = null;
  if (state.lastFocused && state.lastFocused.isConnected) {
    state.lastFocused.focus();
  }
  state.lastFocused = null;
}

function buildMemberRow(member) {
  const row = document.createElement("div");
  row.className = "member-row";
  const m = member || {};
  const activityOptions = ACTIVITY_OPTIONS.map(function (pair) {
    return '<option value="' + pair[0] + '"' + (m.activity === pair[0] ? " selected" : "") + ">" + pair[1] + "</option>";
  }).join("");
  const tasteOptions = ["清淡", "适中", "偏辣", "偏甜", "不限"].map(function (t) {
    return '<option value="' + t + '"' + ((m.taste || "不限") === t ? " selected" : "") + ">" + t + "</option>";
  }).join("");
  row.innerHTML =
    '<div class="member-physical">' +
      '<input class="input m-name" type="text" maxlength="20" placeholder="称呼" value="' + esc(m.name || "") + '" aria-label="成员称呼">' +
      '<input class="input m-age" type="number" min="0" max="120" placeholder="年龄" value="' + esc(m.age != null ? m.age : "") + '" aria-label="年龄">' +
      '<select class="select m-gender" aria-label="性别">' +
        '<option value="male"' + (m.gender === "male" ? " selected" : "") + ">男</option>" +
        '<option value="female"' + (m.gender === "female" ? " selected" : "") + ">女</option>" +
      "</select>" +
      '<input class="input m-height" type="number" min="50" max="250" step="0.1" placeholder="身高 cm" value="' + esc(m.height_cm != null ? m.height_cm : "") + '" aria-label="身高">' +
      '<input class="input m-weight" type="number" min="5" max="300" step="0.1" placeholder="体重 kg" value="' + esc(m.weight_kg != null ? m.weight_kg : "") + '" aria-label="体重">' +
      '<select class="select m-activity" aria-label="活动量">' + activityOptions + "</select>" +
      '<button class="remove-member" type="button" aria-label="删除该成员">✕</button>' +
    "</div>" +
    '<div class="member-prefs">' +
      '<label class="pref-field"><span>过敏原</span>' +
        '<input class="input m-allergies" type="text" placeholder="如：花生" value="' + esc((m.allergies || []).join("、")) + '" aria-label="过敏原">' +
      "</label>" +
      '<label class="pref-field"><span>忌口</span>' +
        '<input class="input m-dislikes" type="text" placeholder="如：香菜" value="' + esc((m.dislikes || []).join("、")) + '" aria-label="忌口">' +
      "</label>" +
      '<label class="pref-field"><span>健康状况</span>' +
        '<input class="input m-conditions" type="text" placeholder="如：高血压" value="' + esc((m.conditions || []).join("、")) + '" aria-label="健康状况">' +
      "</label>" +
      '<label class="pref-field"><span>口味</span>' +
        '<select class="select m-taste" aria-label="口味">' + tasteOptions + "</select>" +
      "</label>" +
    "</div>";
  row.querySelector(".remove-member").addEventListener("click", function () {
    const rows = document.querySelectorAll("#memberRows .member-row");
    if (rows.length <= 1) {
      toast("至少保留一位家庭成员。", "error", 2400);
      return;
    }
    row.remove();
  });
  return row;
}

function collectFamilyPayload() {
  const name = document.getElementById("familyName").value.trim();
  if (!name) throw new Error("请填写家庭档案名称。");
  const rows = Array.from(document.querySelectorAll("#memberRows .member-row"));
  const members = [];
  rows.forEach(function (row) {
    const memberName = row.querySelector(".m-name").value.trim();
    const ageRaw = row.querySelector(".m-age").value.trim();
    const heightRaw = row.querySelector(".m-height").value.trim();
    const weightRaw = row.querySelector(".m-weight").value.trim();
    if (!memberName && !ageRaw && !heightRaw && !weightRaw) return;
    if (!memberName) throw new Error("请填写每位成员的称呼。");
    if (!ageRaw || !heightRaw || !weightRaw) throw new Error("请完整填写「" + memberName + "」的年龄、身高和体重。");
    const age = Number(ageRaw);
    const height = Number(heightRaw);
    const weight = Number(weightRaw);
    if (!isFinite(age) || !isFinite(height) || !isFinite(weight)) {
      throw new Error("「" + memberName + "」的年龄、身高、体重必须是数字。");
    }
    members.push({
      name: memberName,
      age: age,
      gender: row.querySelector(".m-gender").value,
      height_cm: height,
      weight_kg: weight,
      activity: row.querySelector(".m-activity").value,
      allergies: splitList(row.querySelector(".m-allergies").value),
      dislikes: splitList(row.querySelector(".m-dislikes").value),
      conditions: splitList(row.querySelector(".m-conditions").value),
      taste: row.querySelector(".m-taste").value,
    });
  });
  if (!members.length) throw new Error("请至少添加一位家庭成员。");
  return {
    name: name,
    members: members,
    preferences: { allergies: [], dislikes: [], conditions: [], taste: "不限" },
  };
}

async function saveFamily() {
  const button = document.getElementById("btnSaveFamily");
  let payload;
  try {
    payload = collectFamilyPayload();
  } catch (error) {
    toast(error.message, "error", 3600);
    return;
  }
  button.disabled = true;
  try {
    let saved;
    if (state.editingFamilyId) {
      saved = await api("/api/families/" + state.editingFamilyId, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
    } else {
      saved = await api("/api/families", {
        method: "POST",
        body: JSON.stringify(payload),
      });
    }
    await loadFamilies(saved.id);
    closeFamilyModal();
    toast("家庭档案已保存。", "success", 2600);
  } catch (error) {
    toast(error.message, "error", 4000);
  } finally {
    button.disabled = false;
  }
}

async function deleteFamily() {
  if (!state.editingFamilyId) return;
  const family = currentFamily();
  const name = family ? family.name : "该档案";
  if (!window.confirm("确定删除「" + name + "」吗？删除后历史记录仍会保留，但不再显示在家庭历史中。")) return;
  try {
    await api("/api/families/" + state.editingFamilyId, { method: "DELETE" });
    closeFamilyModal();
    await loadFamilies(null);
    toast("家庭档案已删除。", "info", 2600);
  } catch (error) {
    toast(error.message, "error", 4000);
  }
}

/* ---------- 生成 ---------- */

function showLoading() {
  const overlay = document.getElementById("loading");
  overlay.classList.remove("hidden");
  const tip = document.getElementById("loadingTip");
  const progress = document.querySelector(".progress-fill");
  resetStreamPreview();
  state.streaming = false;
  state.cancelled = false;
  progress.style.width = "8%";
  let index = 0;
  tip.textContent = LOADING_TIPS[0];
  let step = 0;
  state.loadingTimer = setInterval(function () {
    if (state.streaming) return;
    index = (index + 1) % LOADING_TIPS.length;
    tip.textContent = LOADING_TIPS[index];
  }, 2200);
  state.progressTimer = setInterval(function () {
    step = Math.min(step + 1, 8);
    progress.style.width = String(8 + step * 9) + "%";
  }, 1800);
}

function hideLoading() {
  document.getElementById("loading").classList.add("hidden");
  clearInterval(state.loadingTimer);
  clearInterval(state.progressTimer);
  state.streaming = false;
  state.abortController = null;
}

function cancelGenerate() {
  if (!state.abortController) return;
  state.cancelled = true;
  state.abortController.abort();
}

function setStreamStatus(message) {
  if (!message) return;
  state.streaming = true;
  document.getElementById("loadingTip").textContent = message;
}

function resetStreamPreview() {
  const preview = document.getElementById("streamPreview");
  if (!preview) return;
  preview.textContent = "";
  preview.classList.add("hidden");
}

function appendStreamText(text) {
  const preview = document.getElementById("streamPreview");
  if (!preview || !text) return;
  state.streaming = true;
  preview.classList.remove("hidden");
  preview.textContent = (preview.textContent + text).slice(-4000);
  preview.scrollTop = preview.scrollHeight;
}

function parseSseBlock(block) {
  let eventName = "";
  let dataLine = "";
  block.split("\n").forEach(function (line) {
    if (line.indexOf("event:") === 0) eventName = line.slice(6).trim();
    else if (line.indexOf("data:") === 0) dataLine = line.slice(5).trim();
  });
  if (!eventName) return null;
  let data = {};
  if (dataLine) {
    try {
      data = JSON.parse(dataLine);
    } catch (error) {
      return null;
    }
  }
  return { event: eventName, data: data };
}

async function generateRecipeStream(payload, signal) {
  const response = await fetch("/api/generate/stream", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: signal,
  });
  if (response.status === 404 || response.status === 405) {
    const unsupported = new Error("流式接口不可用。");
    unsupported.streamUnsupported = true;
    throw unsupported;
  }
  if (!response.ok) {
    let errorPayload = null;
    try {
      errorPayload = await response.json();
    } catch (error) {
      /* 非 JSON 错误响应 */
    }
    const detail = (errorPayload && errorPayload.error) || {};
    const streamError = new Error(detail.message || "生成失败（HTTP " + response.status + "）。");
    streamError.code = detail.code;
    streamError.status = response.status;
    streamError.businessError = true;
    throw streamError;
  }
  if (!response.body || !response.body.getReader) {
    const unsupported = new Error("当前浏览器不支持流式读取。");
    unsupported.streamUnsupported = true;
    throw unsupported;
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let resultData = null;
  let streamError = null;

  while (true) {
    const chunk = await reader.read();
    if (chunk.done) break;
    buffer += decoder.decode(chunk.value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const event = parseSseBlock(block);
      if (event) {
        if (event.event === "token") appendStreamText(event.data.text || "");
        else if (event.event === "status") {
          if (event.data.reset) resetStreamPreview();
          setStreamStatus(event.data.message);
        } else if (event.event === "heartbeat") {
          setStreamStatus(event.data.message);
        } else if (event.event === "result") {
          resultData = event.data;
        } else if (event.event === "error") {
          streamError = event.data;
        }
      }
      boundary = buffer.indexOf("\n\n");
    }
  }

  if (streamError) {
    const error = new Error(streamError.message || "生成失败。");
    error.code = streamError.code;
    error.businessError = true;
    throw error;
  }
  if (!resultData || !resultData.result) {
    const error = new Error("流式响应未返回结果。");
    error.streamUnsupported = true;
    throw error;
  }
  return resultData;
}

async function generateRecipe() {
  if (!state.currentFamilyId) {
    toast("请先创建或选择一个家庭档案。", "error", 3200);
    openFamilyModal(currentFamily());
    return;
  }
  const button = document.getElementById("btnGenerate");
  const payload = {
    family_id: state.currentFamilyId,
    ingredients: state.ingredients,
    planned_ingredients: state.planned_ingredients,
    pantry_ingredients: state.pantry_ingredients,
    options: {
      meals_per_day: Number(document.getElementById("optMeals").value),
      budget_yuan: Number(document.getElementById("optBudget").value) || 0,
      max_minutes: Number(document.getElementById("optMinutes").value) || 40,
      extra: document.getElementById("optExtra").value.trim(),
    },
    force_demo: document.getElementById("optForceDemo").checked,
  };
  button.disabled = true;
  showLoading();
  const controller = new AbortController();
  state.abortController = controller;
  try {
    let data;
    try {
      data = await generateRecipeStream(payload, controller.signal);
    } catch (streamError) {
      if (streamError.name === "AbortError" || state.cancelled) throw streamError;
      if (streamError.businessError) throw streamError;
      // 流式接口不可用时回退到同步生成，保证旧浏览器/代理环境仍可用。
      setStreamStatus("流式接口不可用，正在切换同步生成…");
      data = await api("/api/generate", {
        method: "POST",
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
    }
    applyResult(data.result);
    activateTab("recipe");
    await loadHistory();
    toast(data.result.meta.demo ? "已生成内置演示食谱。" : "食谱生成完成，已保存到历史记录。", "success", 3200);
    window.scrollTo({ top: 0, behavior: "smooth" });
  } catch (error) {
    if (error.name === "AbortError" || state.cancelled) {
      toast("已取消生成。", "info", 2400);
    } else {
      toast(error.message, "error", 6500);
    }
  } finally {
    hideLoading();
    button.disabled = false;
  }
}

function applyResult(result) {
  state.result = result;
  state.shoppingChecked = new Set();
  renderResult();
}

/* ---------- 结果渲染 ---------- */

function renderResult() {
  const has = Boolean(state.result);
  document.getElementById("recipeEmpty").classList.toggle("hidden", has);
  document.getElementById("recipeResult").classList.toggle("hidden", !has);
  document.getElementById("nutritionEmpty").classList.toggle("hidden", has);
  document.getElementById("nutritionResult").classList.toggle("hidden", !has);
  document.getElementById("shoppingEmpty").classList.toggle("hidden", has);
  document.getElementById("shoppingResult").classList.toggle("hidden", !has);
  if (!has) return;
  renderRecipe(state.result);
  renderNutrition(state.result);
  renderShopping(state.result);
}

function renderRecipe(result) {
  const meta = result.meta || {};
  const banners = [];
  if ((result.allergen_warnings || []).length) {
    banners.push(
      '<div class="banner danger"><span class="banner-icon">⚠️</span><div><strong>过敏原提示</strong>' +
      result.allergen_warnings.map(esc).join("；") +
      "</div></div>"
    );
  }
  if (meta.demo) {
    banners.push(
      '<div class="banner warn"><span class="banner-icon">🎛️</span><div><strong>演示模式</strong>' +
      "当前展示的是内置演示食谱。在项目根目录的 .env 中填写 LLM_API_KEY 后，系统会调用 DeepSeek 根据家庭档案实时生成。" +
      "</div></div>"
    );
  }
  const checks = meta.checks || {};
  const checkIssues = [];
  if (checks.meals_ok === false) checkIssues.push("餐数与设置的每日餐数不一致");
  if (checks.time_ok === false) checkIssues.push("存在超过单餐时限的餐次");
  if (!meta.demo && checks.out_of_list_ok === false) checkIssues.push("使用了清单外食材");
  if (checks.dislikes_ok === false) checkIssues.push("检测到家庭成员忌口食材");
  if (checkIssues.length) {
    banners.push(
      '<div class="banner warn"><span class="banner-icon">⚠️</span><div><strong>复核提示</strong>' +
      esc(checkIssues.join("；")) +
      "。请查看营养分析页的建议或重新生成。" +
      "</div></div>"
    );
  }

  const daily = result.daily_nutrition || {};
  const requestOptions = meta.request_options || {};
  const budgetChip = isFinite(Number(requestOptions.budget_yuan)) && requestOptions.budget_yuan != null
    ? '<span class="meta-chip">预算 ¥' + fmt(requestOptions.budget_yuan) + "</span>"
    : "";
  const minutesChip = isFinite(Number(requestOptions.max_minutes)) && requestOptions.max_minutes != null
    ? '<span class="meta-chip">单餐 ≤ ' + fmt(requestOptions.max_minutes) + " 分钟</span>"
    : "";
  const head =
    '<div class="result-head">' +
      '<div><h2>' + esc(result.title) + "</h2>" +
      '<p class="result-summary">' + esc(result.summary) + "</p>" +
      '<div class="result-meta">' +
        '<span class="meta-chip">' + esc(meta.generated_at || "") + "</span>" +
        '<span class="meta-chip">' + result.meals.length + " 餐 · " +
          result.meals.reduce(function (sum, meal) { return sum + meal.dishes.length; }, 0) + " 道菜</span>" +
        budgetChip + minutesChip +
        '<span class="meta-chip' + (meta.demo ? " demo" : "") + '">' + (meta.demo ? "内置演示引擎" : esc(meta.model || "DeepSeek")) + "</span>" +
        (meta.constraint_retry ? '<span class="meta-chip">已按约束修正</span>' : "") +
        (meta.elapsed_ms ? '<span class="meta-chip">' + formatElapsed(meta.elapsed_ms) + "</span>" : "") +
      "</div>" +
      '<p class="result-disclaimer">营养数据为估算，结果仅供参考，不替代医生或营养师建议。</p></div>' +
      '<div class="result-actions"><button class="btn soft small" type="button" data-action="expand">展开全部</button>' +
      '<button class="btn small" type="button" data-action="regenerate">重新生成</button></div>' +
    "</div>";

  const metrics =
    '<div class="daily-strip">' +
      metric("全家能量", daily.calories, "kcal") +
      metric("蛋白质", daily.protein_g, "g") +
      metric("脂肪", daily.fat_g, "g") +
      metric("碳水", daily.carbs_g, "g") +
    "</div>";

  const mealsHtml = result.meals.map(function (meal, mealIndex) {
    return (
      '<section class="meal-card">' +
        '<div class="meal-head"><h3>' + esc(meal.name) + "</h3>" +
        '<span class="meal-meta">' + meal.dishes.length + " 道 · " + fmt(meal.nutrition.calories) + " kcal</span></div>" +
        '<div class="dish-grid">' +
          meal.dishes.map(function (dish, dishIndex) {
            return dishHtml(dish, mealIndex === 0 && dishIndex === 0);
          }).join("") +
        "</div>" +
      "</section>"
    );
  }).join("");

  document.getElementById("recipeResult").innerHTML = head + banners.join("") + metrics + mealsHtml;
}

function metric(label, value, unit) {
  return (
    '<div class="metric"><div class="metric-label">' + esc(label) + "</div>" +
    '<div class="metric-value">' + fmt(value) + " <small>" + esc(unit) + "</small></div></div>"
  );
}

function dishHtml(dish, open) {
  const ingredients = (dish.ingredients || [])
    .map(function (item) {
      return '<span class="ingredient-pill"><b>' + esc(item.name) + "</b> " + esc(item.amount || "") + "</span>";
    })
    .join("") || '<span class="ingredient-pill">未提供配料</span>';
  const memberPortionText = (dish.member_portions || [])
    .map(function (portion) {
      return esc(portion.name) + " " + Math.round(Number(portion.share || 0) * 100) + "%";
    })
    .join(" · ");
  const memberPortionsHtml = memberPortionText
    ? '<div class="member-portions">份量建议：' + memberPortionText + "</div>"
    : "";
  const steps = (dish.steps || []).length
    ? '<ol class="steps">' + dish.steps.map(function (step) { return "<li>" + esc(step) + "</li>"; }).join("") + "</ol>"
    : '<p class="field-hint">暂无步骤</p>';
  const nutrition = dish.nutrition || {};
  const usda = dish.usda_nutrition;
  const usdaNutrition = usda && usda.nutrition;
  const usdaHtml = usdaNutrition
    ? '<div class="dish-nutrition usda-nutrition">' +
        '<span class="usda-label">USDA 重算' +
          (usda.partial ? "（部分）" : (usda.approximate ? "（近似）" : "")) +
        "</span>" +
        "<span>能量 <b>" + nutrientText(usdaNutrition.calories, 0, "kcal") + "</b></span>" +
        "<span>蛋白质 <b>" + nutrientText(usdaNutrition.protein_g, 1, "g") + "</b></span>" +
        "<span>脂肪 <b>" + nutrientText(usdaNutrition.fat_g, 1, "g") + "</b></span>" +
        "<span>碳水 <b>" + nutrientText(usdaNutrition.carbs_g, 1, "g") + "</b></span>" +
        "<span>膳食纤维 <b>" + nutrientText(usdaNutrition.fiber_g, 1, "g") + "</b></span>" +
        "<span>钠 <b>" + nutrientText(usdaNutrition.sodium_mg, 0, "mg") + "</b></span>" +
        (usda.unmapped && usda.unmapped.length
          ? '<span class="usda-warning">未匹配：' + esc(usda.unmapped.join("、")) + "</span>"
          : "") +
      "</div>"
    : "";
  return (
    "<details class=\"dish\"" + (open ? " open" : "") + ">" +
      "<summary>" +
        '<div class="dish-title"><h4>' + esc(dish.name) + "</h4>" +
        '<div class="dish-meta"><span>⏱ ' + fmt(dish.cooking_time_min) + " 分钟</span>" +
        "<span>🔥 " + fmt(nutrition.calories) + " kcal</span></div></div>" +
        '<span class="chevron" aria-hidden="true">▾</span>' +
      "</summary>" +
      '<div class="dish-body">' +
        '<div class="ingredients-inline">' + ingredients + "</div>" +
        memberPortionsHtml +
        steps +
        '<div class="dish-nutrition">' +
          "<span>蛋白质 <b>" + fmt(nutrition.protein_g, 1) + " g</b></span>" +
          "<span>脂肪 <b>" + fmt(nutrition.fat_g, 1) + " g</b></span>" +
          "<span>碳水 <b>" + fmt(nutrition.carbs_g, 1) + " g</b></span>" +
          "<span>膳食纤维 <b>" + fmt(nutrition.fiber_g, 1) + " g</b></span>" +
          "<span>钠 <b>" + fmt(nutrition.sodium_mg) + " mg</b></span>" +
        "</div>" +
        usdaHtml +
        (dish.tips ? '<div class="dish-tip">💡 ' + esc(dish.tips) + "</div>" : "") +
      "</div>" +
    "</details>"
  );
}

function renderNutrition(result) {
  const daily = result.daily_nutrition || {};
  const targets = result.targets || { total: {}, members: [], notes: [] };
  const total = targets.total || {};
  const sodiumTarget = (targets.members || []).reduce(function (sum, member) {
    return sum + Number(member.sodium_mg || 0);
  }, 0);
  // 兼容升级前保存的历史结果：旧数据没有 fiber_g 目标，按每位成员 25 g 兜底。
  const fiberTarget = Number(total.fiber_g) || (targets.members || []).length * 25;

  const rows =
    nutrientRow("能量", daily.calories, total.calories, "kcal") +
    nutrientRow("蛋白质", daily.protein_g, total.protein_g, "g") +
    nutrientRow("脂肪", daily.fat_g, total.fat_g, "g") +
    nutrientRow("碳水", daily.carbs_g, total.carbs_g, "g") +
    nutrientRow("膳食纤维", daily.fiber_g, fiberTarget, "g") +
    nutrientRow("钠", daily.sodium_mg, sodiumTarget, "mg");

  const membersHtml = (targets.members || []).map(function (member) {
    return (
      "<tr><td>" + esc(member.name) + "</td>" +
      "<td>" + fmt(member.bmr) + "</td>" +
      "<td>" + fmt(member.tdee) + "</td>" +
      "<td>" + fmt(member.calories) + " kcal</td>" +
      "<td>" + fmt(member.protein_g, 1) + " g</td>" +
      "<td>" + fmt(member.carbs_g, 1) + " g</td>" +
      "<td>" + fmt(member.fat_g, 1) + " g</td>" +
      "<td>" + fmt(member.sodium_mg) + " mg</td></tr>"
    );
  }).join("");

  const healthNotes = (result.health_notes || []).map(function (note) {
    return '<li class="warn">' + esc(note) + "</li>";
  }).join("");
  const targetNotes = (targets.notes || []).map(function (note) {
    return "<li>" + esc(note) + "</li>";
  }).join("");
  const notes = healthNotes + targetNotes;

  const usdaDaily = result.usda_daily_nutrition;
  const usdaSummary = result.usda_nutrition_summary || {};
  let usdaSection = "";
  if (usdaDaily) {
    const usdaRows =
      usdaLine("能量", usdaDaily.calories, "kcal", 0) +
      usdaLine("蛋白质", usdaDaily.protein_g, "g", 1) +
      usdaLine("脂肪", usdaDaily.fat_g, "g", 1) +
      usdaLine("碳水", usdaDaily.carbs_g, "g", 1) +
      usdaLine("膳食纤维", usdaDaily.fiber_g, "g", 1) +
      usdaLine("钠", usdaDaily.sodium_mg, "mg", 0);
    usdaSection =
      '<div class="section-card"><h3>USDA 按配料重算</h3>' +
        '<p class="section-sub">按配料用量 × USDA FoodData Central 每 100 g 数据估算；' +
        (usdaSummary.partial ? "存在未匹配食材或缺失值，以下为部分估算。" : "所有配料均已匹配。") +
        (usdaSummary.approximate ? " 部分用量/食材为近似值。" : "") +
        "</p>" + usdaRows +
        (usdaSummary.unmapped && usdaSummary.unmapped.length
          ? '<p class="field-hint">未匹配食材：' + esc(usdaSummary.unmapped.join("、")) + "</p>"
          : "") +
        '<p class="field-hint">USDA 数据为每 100 g 可食部；用量按常见大小近似，仅供参考。</p>' +
      "</div>";
  }

  const memberDaily = result.member_daily || [];
  let memberSection = "";
  if (memberDaily.length) {
    const memberRows = memberDaily.map(function (row) {
      const ratio = Number(row.calorie_ratio);
      const ratioText = isFinite(ratio) ? Math.round(ratio * 100) + "%" : "—";
      return (
        "<tr><td>" + esc(row.name) + "</td>" +
        "<td>" + Math.round(Number(row.share || 0) * 100) + "%</td>" +
        "<td>" + nutrientText(row.calories, 0, "kcal") + "</td>" +
        "<td>" + (row.target_calories == null ? "—" : fmt(row.target_calories) + " kcal") + "</td>" +
        "<td>" + ratioText + "</td>" +
        "<td>" + nutrientText(row.protein_g, 1, "g") + "</td>" +
        "<td>" + nutrientText(row.carbs_g, 1, "g") + "</td>" +
        "<td>" + nutrientText(row.fat_g, 1, "g") + "</td>" +
        "<td>" + nutrientText(row.sodium_mg, 0, "mg") + "</td></tr>"
      );
    }).join("");
    memberSection =
      '<div class="section-card"><h3>分成员份量分配</h3>' +
        '<p class="section-sub">按成员能量目标比例分配每道菜份量；这是估算分配，不是精确配餐。</p>' +
        '<div class="table-wrap"><table class="target-table"><thead><tr>' +
          "<th>成员</th><th>份量</th><th>分配能量</th><th>能量目标</th><th>达成</th><th>蛋白质</th><th>碳水</th><th>脂肪</th><th>钠</th>" +
        "</tr></thead><tbody>" + memberRows + "</tbody></table></div></div>";
  }

  document.getElementById("nutritionResult").innerHTML =
    '<div class="section-card"><h3>营养素摄入 vs 全家目标</h3>' +
      '<p class="section-sub">能量与营养数值按全家总份量估算；80%~120% 视为合理区间。</p>' +
      rows + "</div>" +
    usdaSection +
    memberSection +
    '<div class="section-card"><h3>分成员营养目标</h3>' +
      '<p class="section-sub">BMR 为基础代谢，TDEE 为每日总能量消耗（Mifflin-St Jeor 公式）。</p>' +
      '<div class="table-wrap"><table class="target-table"><thead><tr>' +
        "<th>成员</th><th>BMR</th><th>TDEE</th><th>能量</th><th>蛋白质</th><th>碳水</th><th>脂肪</th><th>钠</th>" +
      "</tr></thead><tbody>" + membersHtml + "</tbody></table></div></div>" +
    '<div class="section-card"><h3>饮食建议</h3>' +
      '<p class="section-sub">结合家庭成员健康状况自动生成，仅供参考，不替代专业医疗建议。</p>' +
      (notes ? '<ul class="note-list">' + notes + "</ul>" : '<p class="field-hint">暂无特别建议。</p>') +
    "</div>";
}

function usdaLine(label, value, unit, digits) {
  return (
    '<div class="nutrient-row">' +
      '<span class="nutrient-name">' + esc(label) + "</span>" +
      "<span></span>" +
      '<span class="nutrient-value"><b>' + nutrientText(value, digits, unit) + "</b></span>" +
    "</div>"
  );
}

function nutrientRow(label, value, target, unit) {
  const ratio = target > 0 ? Number(value) / Number(target) : 0;
  const width = Math.min(ratio * 100, 100);
  let cls = "";
  if (ratio > 1.2) cls = " high";
  else if (ratio >= 0.8) cls = " ok";
  const percentText = target > 0 ? Math.round(ratio * 100) + "%" : "—";
  return (
    '<div class="nutrient-row">' +
      '<span class="nutrient-name">' + esc(label) + "</span>" +
      '<div class="nutrient-bar" role="img" aria-label="' + esc(label) + " 完成度 " + percentText + '">' +
        '<div class="nutrient-fill' + cls + '" style="width:' + width.toFixed(1) + '%"></div>' +
      "</div>" +
      '<span class="nutrient-value"><b>' + fmt(value) + " " + esc(unit) + "</b> / " + fmt(target) + " · " + percentText + "</span>" +
    "</div>"
  );
}

function renderShopping(result) {
  const items = result.shopping_list || [];
  state.shoppingTotal = items.length;
  if (!items.length) {
    document.getElementById("shoppingResult").innerHTML =
      '<div class="section-card"><h3>暂无需要采购的食材</h3>' +
      '<p class="section-sub">生成食谱后，系统会对比冰箱现有与计划购买食材，按类别列出还需要采购的条目。</p></div>';
    return;
  }
  const groups = {};
  items.forEach(function (item, index) {
    const category = item.category || "其他";
    if (!groups[category]) groups[category] = [];
    groups[category].push({ item: item, index: index });
  });
  const groupsHtml = Object.keys(groups).map(function (category) {
    const rows = groups[category].map(function (entry) {
      const checked = state.shoppingChecked.has(entry.index);
      return (
        '<label class="shopping-item' + (checked ? " checked" : "") + '">' +
          '<input type="checkbox" data-idx="' + entry.index + '"' + (checked ? " checked" : "") + ">" +
          '<span class="item-name">' + esc(entry.item.name) + "</span>" +
          '<span class="item-amount">' + esc(entry.item.amount || "") + "</span>" +
        "</label>"
      );
    }).join("");
    return '<div class="shopping-group"><h4>' + esc(category) + "（" + groups[category].length + "）</h4>" + rows + "</div>";
  }).join("");

  document.getElementById("shoppingResult").innerHTML =
    '<div class="section-card"><div class="shopping-head"><div><h3>今日采购清单</h3>' +
      '<p class="section-sub">以左侧「计划购买食材」为基础；严格模式下菜谱不会使用清单外食材（演示模式除外）。</p></div>' +
      '<div class="result-actions"><button class="btn soft small" type="button" data-action="check-all">全部勾选</button>' +
      '<button class="btn ghost small" type="button" data-action="reset-checks">重置</button></div></div>' +
      '<p class="progress-text" id="shoppingProgress"></p></div>' + groupsHtml;
  updateShoppingProgress();
}

function updateShoppingProgress() {
  const el = document.getElementById("shoppingProgress");
  if (!el) return;
  el.textContent = "已备齐 " + state.shoppingChecked.size + " / " + state.shoppingTotal + " 项";
}

/* ---------- 历史记录 ---------- */

async function loadHistory() {
  if (!state.currentFamilyId) {
    state.history = [];
    renderHistory();
    return;
  }
  try {
    state.history = await api("/api/history?family_id=" + state.currentFamilyId);
  } catch (error) {
    state.history = [];
    toast(error.message, "error", 3200);
  }
  renderHistory();
}

function renderHistory() {
  const has = state.history.length > 0;
  document.getElementById("historyEmpty").classList.toggle("hidden", has);
  document.getElementById("historyResult").classList.toggle("hidden", !has);
  if (!has) return;
  const list = state.history.map(function (item) {
    return (
      '<div class="history-item">' +
        '<button class="star-btn' + (item.favorite ? " on" : "") + '" type="button" data-action="favorite" data-id="' + item.id + '" ' +
          'aria-label="' + (item.favorite ? "取消收藏" : "收藏") + '">' + (item.favorite ? "★" : "☆") + "</button>" +
        '<div class="history-body"><h4>' + esc(item.title) + "</h4>" +
          "<p>" + esc(item.summary || "点击查看完整食谱") + "</p></div>" +
        '<span class="history-date">' + esc(formatDate(item.created_at)) + "</span>" +
        '<div class="history-actions">' +
          '<button class="btn small" type="button" data-action="view" data-id="' + item.id + '">查看</button>' +
          '<button class="btn danger small" type="button" data-action="delete" data-id="' + item.id + '">删除</button>' +
        "</div>" +
      "</div>"
    );
  }).join("");
  document.getElementById("historyResult").innerHTML =
    '<div class="section-card"><h3>历史食谱</h3>' +
      '<p class="section-sub">当前家庭共保存 ' + state.history.length + " 份方案，收藏的方案会排在前面。</p></div>" +
    '<div class="history-list">' + list + "</div>";
}

async function viewHistory(id) {
  try {
    const item = await api("/api/history/" + id);
    applyResult(item.result);
    activateTab("recipe");
    window.scrollTo({ top: 0, behavior: "smooth" });
    toast("已加载历史食谱。", "info", 2400);
  } catch (error) {
    toast(error.message, "error", 4000);
  }
}

async function deleteHistory(id) {
  if (!window.confirm("确定删除这条历史记录吗？")) return;
  try {
    await api("/api/history/" + id, { method: "DELETE" });
    await loadHistory();
    toast("历史记录已删除。", "info", 2400);
  } catch (error) {
    toast(error.message, "error", 4000);
  }
}

async function toggleFavorite(id) {
  try {
    await api("/api/history/" + id + "/favorite", { method: "POST" });
    await loadHistory();
  } catch (error) {
    toast(error.message, "error", 4000);
  }
}

/* ---------- 标签页 ---------- */

function activateTab(name) {
  state.activeTab = name;
  document.querySelectorAll(".tab").forEach(function (tab) {
    const active = tab.dataset.tab === name;
    tab.classList.toggle("active", active);
    tab.setAttribute("aria-selected", active ? "true" : "false");
    tab.setAttribute("tabindex", active ? "0" : "-1");
  });
  document.querySelectorAll(".tab-panel").forEach(function (panel) {
    panel.classList.toggle("active", panel.id === "panel-" + name);
  });
}

/* ---------- 事件绑定 ---------- */

function bindEvents() {
  document.getElementById("btnOpenFamily").addEventListener("click", function () {
    openFamilyModal(currentFamily());
  });
  document.getElementById("btnEditFamily").addEventListener("click", function () {
    openFamilyModal(currentFamily());
  });

  document.querySelectorAll("[data-close='familyModal']").forEach(function (el) {
    el.addEventListener("click", closeFamilyModal);
  });

  document.addEventListener("keydown", function (event) {
    const modal = document.getElementById("familyModal");
    const modalOpen = !modal.classList.contains("hidden");
    if (event.key === "Escape" && modalOpen) {
      closeFamilyModal();
    }
    if (event.key === "Tab" && modalOpen) {
      const focusable = Array.from(
        modal.querySelectorAll(
          'button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [href], [tabindex]:not([tabindex="-1"])'
        )
      ).filter(function (el) { return el.offsetParent !== null; });
      if (focusable.length) {
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    }
    if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
      event.preventDefault();
      generateRecipe();
    }
  });

  document.getElementById("familySelect").addEventListener("change", async function (event) {
    state.currentFamilyId = Number(event.target.value) || null;
    persistCurrentFamily();
    renderFamilySummary();
    await loadHistory();
  });

  document.getElementById("btnAddMember").addEventListener("click", function () {
    document.getElementById("memberRows").appendChild(buildMemberRow(null));
  });
  document.getElementById("btnSaveFamily").addEventListener("click", saveFamily);
  document.getElementById("btnDeleteFamily").addEventListener("click", deleteFamily);
  document.getElementById("familyForm").addEventListener("submit", function (event) {
    event.preventDefault();
    saveFamily();
  });

  document.getElementById("btnAddIngredient").addEventListener("click", function () {
    const nameInput = document.getElementById("inputIngredientName");
    const amountInput = document.getElementById("inputIngredientAmount");
    if (addIngredient(nameInput.value, amountInput.value)) {
      nameInput.value = "";
      amountInput.value = "";
      nameInput.focus();
    }
  });
  ["inputIngredientName", "inputIngredientAmount"].forEach(function (id) {
    document.getElementById(id).addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        document.getElementById("btnAddIngredient").click();
      }
    });
  });

  document.getElementById("ingredientList").addEventListener("click", function (event) {
    const button = event.target.closest(".tag-remove");
    if (button) removeIngredient(Number(button.dataset.index));
  });

  document.getElementById("btnParseFridge").addEventListener("click", async function () {
    const input = document.getElementById("inputParseFridge");
    const added = await parseIngredientSentence(input.value, "fridge");
    if (added) input.value = "";
  });
  document.getElementById("inputParseFridge").addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      document.getElementById("btnParseFridge").click();
    }
  });
  document.getElementById("btnParsePlanned").addEventListener("click", async function () {
    const input = document.getElementById("inputParsePlanned");
    const added = await parseIngredientSentence(input.value, "planned");
    if (added) input.value = "";
  });
  document.getElementById("inputParsePlanned").addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      document.getElementById("btnParsePlanned").click();
    }
  });

  document.getElementById("quickIngredients").addEventListener("click", function (event) {
    const chip = event.target.closest(".chip");
    if (!chip) return;
    const name = chip.dataset.name;
    const existingIndex = state.ingredients.findIndex(function (item) { return item.name === name; });
    if (existingIndex !== -1) {
      removeIngredient(existingIndex);
    } else {
      addIngredient(name, "");
    }
  });

  document.getElementById("btnAddPlanned").addEventListener("click", function () {
    const nameInput = document.getElementById("inputPlannedName");
    const amountInput = document.getElementById("inputPlannedAmount");
    if (addPlanned(nameInput.value, amountInput.value)) {
      nameInput.value = "";
      amountInput.value = "";
      nameInput.focus();
    }
  });
  ["inputPlannedName", "inputPlannedAmount"].forEach(function (id) {
    document.getElementById(id).addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        document.getElementById("btnAddPlanned").click();
      }
    });
  });

  document.getElementById("plannedList").addEventListener("click", function (event) {
    const button = event.target.closest(".tag-remove");
    if (button) removePlanned(Number(button.dataset.plannedIndex));
  });

  document.getElementById("quickPlanned").addEventListener("click", function (event) {
    const chip = event.target.closest(".chip");
    if (!chip) return;
    const name = chip.dataset.plannedName;
    const existingIndex = state.planned_ingredients.findIndex(function (item) { return item.name === name; });
    if (existingIndex !== -1) {
      removePlanned(existingIndex);
    } else {
      addPlanned(name, "");
    }
  });

  document.getElementById("btnAddPantry").addEventListener("click", function () {
    const nameInput = document.getElementById("inputPantryName");
    const amountInput = document.getElementById("inputPantryAmount");
    if (addPantry(nameInput.value, amountInput.value)) {
      nameInput.value = "";
      amountInput.value = "";
      nameInput.focus();
    }
  });
  ["inputPantryName", "inputPantryAmount"].forEach(function (id) {
    document.getElementById(id).addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        event.preventDefault();
        document.getElementById("btnAddPantry").click();
      }
    });
  });

  document.getElementById("pantryList").addEventListener("click", function (event) {
    const button = event.target.closest(".tag-remove");
    if (button) removePantry(Number(button.dataset.pantryIndex));
  });

  document.getElementById("quickPantry").addEventListener("click", function (event) {
    const chip = event.target.closest(".chip");
    if (!chip) return;
    const name = chip.dataset.pantryName;
    const existingIndex = state.pantry_ingredients.findIndex(function (item) { return item.name === name; });
    if (existingIndex !== -1) {
      removePantry(existingIndex);
    } else {
      addPantry(name, "");
    }
  });

  document.getElementById("btnGenerate").addEventListener("click", generateRecipe);
  document.getElementById("btnCancelGenerate").addEventListener("click", cancelGenerate);

  document.querySelectorAll(".tab").forEach(function (tab) {
    tab.addEventListener("click", function () { activateTab(tab.dataset.tab); });
  });

  const tabList = document.querySelector(".tabs");
  if (tabList) {
    tabList.addEventListener("keydown", function (event) {
      const tabs = Array.from(tabList.querySelectorAll(".tab"));
      const current = tabs.indexOf(document.activeElement);
      if (current === -1) return;
      let next = null;
      if (event.key === "ArrowRight") next = (current + 1) % tabs.length;
      else if (event.key === "ArrowLeft") next = (current - 1 + tabs.length) % tabs.length;
      else if (event.key === "Home") next = 0;
      else if (event.key === "End") next = tabs.length - 1;
      if (next != null) {
        event.preventDefault();
        tabs[next].focus();
        activateTab(tabs[next].dataset.tab);
      }
    });
  }

  document.getElementById("recipeResult").addEventListener("click", function (event) {
    const action = event.target.closest("[data-action]");
    if (!action) return;
    if (action.dataset.action === "expand") {
      const details = Array.from(document.querySelectorAll("#recipeResult details"));
      const anyClosed = details.some(function (item) { return !item.open; });
      details.forEach(function (item) { item.open = anyClosed; });
      action.textContent = anyClosed ? "收起全部" : "展开全部";
    }
    if (action.dataset.action === "regenerate") generateRecipe();
  });

  document.getElementById("shoppingResult").addEventListener("change", function (event) {
    const input = event.target;
    if (!input.matches("input[type='checkbox'][data-idx]")) return;
    const index = Number(input.dataset.idx);
    if (input.checked) state.shoppingChecked.add(index);
    else state.shoppingChecked.delete(index);
    input.closest(".shopping-item").classList.toggle("checked", input.checked);
    updateShoppingProgress();
  });

  document.getElementById("shoppingResult").addEventListener("click", function (event) {
    const action = event.target.closest("[data-action]");
    if (!action) return;
    if (action.dataset.action === "check-all") {
      state.shoppingChecked = new Set(Array.from({ length: state.shoppingTotal }, function (_, i) { return i; }));
      renderShopping(state.result);
    }
    if (action.dataset.action === "reset-checks") {
      state.shoppingChecked = new Set();
      renderShopping(state.result);
    }
  });

  document.getElementById("historyResult").addEventListener("click", function (event) {
    const action = event.target.closest("[data-action]");
    if (!action) return;
    const id = Number(action.dataset.id);
    if (action.dataset.action === "view") viewHistory(id);
    if (action.dataset.action === "delete") deleteHistory(id);
    if (action.dataset.action === "favorite") toggleFavorite(id);
  });
}
