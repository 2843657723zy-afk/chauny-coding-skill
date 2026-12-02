/**
 * Runtime shadow-clipping audit for rendered DOM trees.
 *
 * Detects visible elements whose outer `box-shadow` or `filter: drop-shadow(...)`
 * extends past a clipping ancestor (`overflow: hidden|clip|auto|scroll`, `clip-path`,
 * or `contain: paint|strict|content`) or the viewport edge (`checkViewport: true`).
 *
 * Usage:
 *   Pass `auditShadowClipping` into Playwright `page.evaluate(auditShadowClipping)`
 *   or run directly in browser DevTools Console.
 */
function auditShadowClipping(options) {
  const opts = options || {};
  const tolerance = typeof opts.tolerance === "number" ? opts.tolerance : 1;
  const maxItems = typeof opts.maxItems === "number" ? opts.maxItems : 40;
  const checkViewport = typeof opts.checkViewport === "boolean" ? opts.checkViewport : true;
  const clipOverflow = new Set(["hidden", "clip", "auto", "scroll"]);

  function splitLayers(raw) {
    const layers = [];
    let buf = "";
    let depth = 0;
    for (let i = 0; i < raw.length; i += 1) {
      const ch = raw[i];
      if (ch === "(") depth += 1;
      else if (ch === ")") depth = Math.max(0, depth - 1);
      if (ch === "," && depth === 0) {
        layers.push(buf.trim());
        buf = "";
      } else {
        buf += ch;
      }
    }
    if (buf.trim()) layers.push(buf.trim());
    return layers;
  }

  function stripBalancedFunctions(raw) {
    let out = "";
    let i = 0;
    while (i < raw.length) {
      const m = raw.slice(i).match(/^[a-zA-Z-]+\(/);
      if (m) {
        let depth = 1;
        i += m[0].length;
        while (i < raw.length && depth > 0) {
          if (raw[i] === "(") depth += 1;
          else if (raw[i] === ")") depth -= 1;
          i += 1;
        }
        out += " ";
      } else {
        out += raw[i];
        i += 1;
      }
    }
    return out;
  }

  function extractDropShadows(filterVal) {
    if (!filterVal || filterVal === "none") return [];
    const bodies = [];
    const rx = /drop-shadow\(/gi;
    let m;
    while ((m = rx.exec(filterVal)) !== null) {
      let idx = m.index + m[0].length;
      let depth = 1;
      const start = idx;
      while (idx < filterVal.length && depth > 0) {
        if (filterVal[idx] === "(") depth += 1;
        else if (filterVal[idx] === ")") depth -= 1;
        idx += 1;
      }
      if (depth === 0) {
        bodies.push(filterVal.slice(start, idx - 1));
        rx.lastIndex = idx;
      }
    }
    return bodies;
  }

  function computeShadowExtent(boxShadow, filterVal) {
    const extent = { top: 0, right: 0, bottom: 0, left: 0 };
    let hasOuter = false;

    if (boxShadow && boxShadow !== "none") {
      for (const layer of splitLayers(boxShadow)) {
        if (/\binset\b/i.test(layer)) continue;
        // Strip nested/hyphenated color functions like rgb(...)/oklch(...)/color-mix(...)
        const stripped = stripBalancedFunctions(layer).replace(/#[0-9a-f]{3,8}\b/gi, " ");
        const nums = stripped.match(/-?\d+(?:\.\d+)?px/g);
        if (!nums || nums.length < 2) continue;
        const ox = parseFloat(nums[0]) || 0;
        const oy = parseFloat(nums[1]) || 0;
        const blur = parseFloat(nums[2]) || 0;
        const spread = parseFloat(nums[3]) || 0;
        const reach = blur + spread;
        if (reach <= 0 && ox === 0 && oy === 0) continue;
        hasOuter = true;
        extent.right = Math.max(extent.right, Math.max(0, ox + reach));
        extent.left = Math.max(extent.left, Math.max(0, -ox + reach));
        extent.bottom = Math.max(extent.bottom, Math.max(0, oy + reach));
        extent.top = Math.max(extent.top, Math.max(0, -oy + reach));
      }
    }

    for (const body of extractDropShadows(filterVal)) {
      const stripped = stripBalancedFunctions(body).replace(/#[0-9a-f]{3,8}\b/gi, " ");
      const nums = stripped.match(/-?\d+(?:\.\d+)?px/g);
      if (!nums || nums.length < 2) continue;
      const ox = parseFloat(nums[0]) || 0;
      const oy = parseFloat(nums[1]) || 0;
      const blur = parseFloat(nums[2]) || 0;
      if (blur <= 0 && ox === 0 && oy === 0) continue;
      hasOuter = true;
      extent.right = Math.max(extent.right, Math.max(0, ox + blur));
      extent.left = Math.max(extent.left, Math.max(0, -ox + blur));
      extent.bottom = Math.max(extent.bottom, Math.max(0, oy + blur));
      extent.top = Math.max(extent.top, Math.max(0, -oy + blur));
    }

    return hasOuter ? extent : null;
  }

  function createsFixedContainingBlock(cs) {
    if (cs.transform && cs.transform !== "none") return true;
    if (cs.perspective && cs.perspective !== "none") return true;
    if (cs.filter && cs.filter !== "none") return true;
    if (cs.backdropFilter && cs.backdropFilter !== "none") return true;
    if (cs.contain && /\b(?:paint|layout|strict|content)\b/.test(cs.contain)) return true;
    if (cs.willChange && /\b(?:transform|perspective|filter|backdrop-filter)\b/.test(cs.willChange)) return true;
    if (cs.containerType && cs.containerType !== "normal") return true;
    return false;
  }

  function nextContainingAncestor(node, nodeCs) {
    const pos = nodeCs.position;
    let anc = node.parentElement;
    if (pos === "fixed") {
      while (anc && anc !== document.documentElement) {
        if (createsFixedContainingBlock(getComputedStyle(anc))) return anc;
        anc = anc.parentElement;
      }
      return null;
    }
    if (pos === "absolute") {
      while (anc && anc !== document.documentElement) {
        const acs = getComputedStyle(anc);
        if ((acs.position && acs.position !== "static") || createsFixedContainingBlock(acs)) return anc;
        anc = anc.parentElement;
      }
      return null;
    }
    return anc && anc !== document.documentElement ? anc : null;
  }

  function describeNode(el) {
    const tag = el.tagName.toLowerCase();
    const id = el.id ? "#" + el.id : "";
    const cls =
      typeof el.className === "string" && el.className.trim()
        ? "." + el.className.trim().split(/\s+/).slice(0, 2).join(".")
        : "";
    return tag + id + cls;
  }

  const root = opts.root || document.body;
  if (!root) return { totalChecked: 0, clippedCount: 0, items: [] };

  const nodes = root.querySelectorAll("*");
  const items = [];
  let totalChecked = 0;
  const vw = typeof window !== "undefined" ? window.innerWidth : 0;
  const vh = typeof window !== "undefined" ? window.innerHeight : 0;

  for (const el of nodes) {
    const cs = getComputedStyle(el);
    if (cs.display === "none" || cs.visibility === "hidden" || parseFloat(cs.opacity) === 0) {
      continue;
    }
    const ext = computeShadowExtent(cs.boxShadow, cs.filter);
    if (!ext) continue;
    const rect = el.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) continue;
    totalChecked += 1;

    let clipped = false;
    let hiddenOutsideScroll = false;
    let cur = el;
    let curCs = cs;
    let anc = nextContainingAncestor(cur, curCs);

    while (anc && anc !== document.documentElement) {
      const acs = getComputedStyle(anc);
      const clipsX = clipOverflow.has(acs.overflowX) || clipOverflow.has(acs.overflow);
      const clipsY = clipOverflow.has(acs.overflowY) || clipOverflow.has(acs.overflow);
      const clipsContain = !!(acs.contain && /\b(?:paint|strict|content)\b/.test(acs.contain));
      const clipsAll = (acs.clipPath && acs.clipPath !== "none") || clipsContain;

      if (clipsX || clipsY || clipsAll) {
        const ar = anc.getBoundingClientRect();
        const clipLeft = ar.left + (parseFloat(acs.borderLeftWidth) || 0);
        const clipTop = ar.top + (parseFloat(acs.borderTopWidth) || 0);
        const clipRight = anc.clientWidth > 0 ? clipLeft + anc.clientWidth : ar.right - (parseFloat(acs.borderRightWidth) || 0);
        const clipBottom = anc.clientHeight > 0 ? clipTop + anc.clientHeight : ar.bottom - (parseFloat(acs.borderBottomWidth) || 0);

        const intersectsX = rect.right > clipLeft && rect.left < clipRight;
        const intersectsY = rect.bottom > clipTop && rect.top < clipBottom;
        if (!intersectsX || !intersectsY) {
          // Element is completely outside this clipping/scroll ancestor's visible area
          hiddenOutsideScroll = true;
          break;
        }

        const isScrollX = (acs.overflowX === "auto" || acs.overflowX === "scroll") && anc.scrollWidth > anc.clientWidth + 1;
        const isScrollY = (acs.overflowY === "auto" || acs.overflowY === "scroll") && anc.scrollHeight > anc.clientHeight + 1;

        const cuts = {};
        if (clipsX || clipsAll) {
          const leftCut = clipLeft - (rect.left - ext.left);
          const rightCut = rect.right + ext.right - clipRight;
          if (leftCut > tolerance && (!isScrollX || rect.left >= clipLeft - tolerance)) {
            cuts.left = Math.round(leftCut);
          }
          if (rightCut > tolerance && (!isScrollX || rect.right <= clipRight + tolerance)) {
            cuts.right = Math.round(rightCut);
          }
        }
        if (clipsY || clipsAll) {
          const topCut = clipTop - (rect.top - ext.top);
          const bottomCut = rect.bottom + ext.bottom - clipBottom;
          if (topCut > tolerance && (!isScrollY || rect.top >= clipTop - tolerance)) {
            cuts.top = Math.round(topCut);
          }
          if (bottomCut > tolerance && (!isScrollY || rect.bottom <= clipBottom + tolerance)) {
            cuts.bottom = Math.round(bottomCut);
          }
        }
        if (Object.keys(cuts).length > 0) {
          clipped = true;
          if (items.length < maxItems) {
            items.push({
              element: describeNode(el),
              clippedBy: describeNode(anc),
              cuts,
              shadowExtent: ext,
            });
          }
          break;
        }
      }
      cur = anc;
      curCs = acs;
      anc = nextContainingAncestor(cur, curCs);
    }

    if (checkViewport && !clipped && !hiddenOutsideScroll && vw > 0 && vh > 0) {
      const intersectsVp = rect.right > 0 && rect.left < vw && rect.bottom > 0 && rect.top < vh;
      if (intersectsVp) {
        const vpCuts = {};
        const leftCut = 0 - (rect.left - ext.left);
        const rightCut = rect.right + ext.right - vw;
        const topCut = 0 - (rect.top - ext.top);
        const bottomCut = rect.bottom + ext.bottom - vh;
        if (leftCut > tolerance && rect.left >= -tolerance) vpCuts.left = Math.round(leftCut);
        if (rightCut > tolerance && rect.right <= vw + tolerance) vpCuts.right = Math.round(rightCut);
        if (topCut > tolerance && rect.top >= -tolerance) vpCuts.top = Math.round(topCut);
        if (bottomCut > tolerance && rect.bottom <= vh + tolerance) vpCuts.bottom = Math.round(bottomCut);
        if (Object.keys(vpCuts).length > 0 && items.length < maxItems) {
          items.push({
            element: describeNode(el),
            clippedBy: "viewport",
            cuts: vpCuts,
            shadowExtent: ext,
          });
        }
      }
    }
  }

  return { totalChecked, clippedCount: items.length, items };
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = { auditShadowClipping };
}
