/* PurrCat GenUI —— 图表与地图组件 */
(function (g) {
  'use strict';
  var G = g.PurrCatGenUI = g.PurrCatGenUI || {};
  var h = G.h, t = G.t, raw = G.raw, U = G.util, C = G.components;
  var esc = G.esc;

  var SERIES_COLORS = ['var(--gui-chart-1)', 'var(--gui-chart-2)', 'var(--gui-chart-3)', 'var(--gui-chart-4)', 'var(--gui-chart-5)', 'var(--gui-chart-6)'];
  var MA_COLORS = ['var(--gui-muted)', 'var(--gui-purple)', 'var(--gui-chart-2)', 'var(--gui-chart-6)'];

  function isNum(v) { return typeof v === 'number' && isFinite(v); }

  function clampNum(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }

  function toNum(v) { var n = Number(v); return isFinite(n) ? n : null; }

  function clampRatio(v) { return Math.max(0, Math.min(2, v)); }

  function barAnimStyle(prevH, newH, index, up) {
    var ratio = newH > 0 && prevH > 0 ? clampRatio(prevH / newH) : 0;
    return 'transform-box:fill-box;transform-origin:center ' + (up ? 'bottom' : 'top') +
      ';--gui-bar-from:' + ratio.toFixed(4) +
      ';animation:gui-bar-spring .62s cubic-bezier(.34,1.56,.64,1) both' +
      ';animation-delay:' + Math.min(index * 12, 160) + 'ms';
  }

  function moveAvg(values, period) {
    var out = [], sum = 0;
    for (var i = 0; i < values.length; i++) {
      var v = values[i];
      if (v == null) { out.push(null); continue; }
      sum += v;
      if (i >= period) sum -= values[i - period];
      out.push(i >= period - 1 ? sum / period : null);
    }
    return out;
  }

  function smartValue(n) {
    if (!isFinite(n)) return '—';
    if (Math.abs(n) >= 1000) return abbr(n);
    return String(Math.round(n * 10) / 10);
  }

  function priceLabel(n) {
    if (!isFinite(n)) return '—';
    if (Math.abs(n) >= 1000) return abbr(n);
    return n.toFixed(2);
  }

  function gridTicks(W, H, pad, min, max, leftFormat, leftCurrency, leftDecimals, rightMin, rightMax, rightFormat, rightCurrency, rightDecimals) {
    var out = '';
    var ticks = 4;
    for (var i = 0; i <= ticks; i++) {
      var frac = i / ticks;
      var y = pad.top + (H - pad.top - pad.bottom) * (1 - frac);
      var leftValue = min + (max - min) * frac;
      out += '<line x1="' + pad.left + '" y1="' + y.toFixed(1) + '" x2="' + (W - pad.right) + '" y2="' + y.toFixed(1) + '" class="gui-chart-grid"/>';
      out += '<text x="' + (pad.left - 8) + '" y="' + (y + 3.5).toFixed(1) + '" class="gui-chart-axis" text-anchor="end">' + esc(fmtValue(leftValue, leftFormat, leftCurrency, leftDecimals)) + '</text>';
      if (rightMin != null) {
        var rightValue = rightMin + (rightMax - rightMin) * frac;
        out += '<text x="' + (W - pad.right + 8) + '" y="' + (y + 3.5).toFixed(1) + '" class="gui-chart-axis" text-anchor="start">' + esc(fmtValue(rightValue, rightFormat, rightCurrency, rightDecimals)) + '</text>';
      }
    }
    return out;
  }

  function bandLabels(W, H, pad, categories) {
    if (!categories.length) return '';
    var innerW = W - pad.left - pad.right;
    var band = innerW / Math.max(1, categories.length);
    var every = Math.ceil(categories.length / 8);
    var out = '';
    categories.forEach(function (label, i) {
      if (i % every !== 0) return;
      var text = String(label == null ? '' : label);
      if (text.length > 12) text = text.slice(0, 11) + '…';
      out += '<text x="' + (pad.left + band * (i + 0.5)).toFixed(1) + '" y="' + (H - pad.bottom + 18) + '" class="gui-chart-axis" text-anchor="middle">' + esc(text) + '</text>';
    });
    return out;
  }

  function abbr(n) {
    if (!isFinite(n)) return '';
    var abs = Math.abs(n);
    if (abs >= 1e9) return (n / 1e9).toFixed(abs >= 1e10 ? 0 : 1) + 'B';
    if (abs >= 1e6) return (n / 1e6).toFixed(abs >= 1e7 ? 0 : 1) + 'M';
    if (abs >= 1e4) return (n / 1e3).toFixed(abs >= 1e5 ? 0 : 1) + 'k';
    if (abs > 0 && abs < 1) return String(Number(n.toFixed(2)));
    return String(Math.round(n));
  }

  function fmtValue(n, format, currency, decimals) {
    if (!isFinite(n)) return '—';
    if (format === 'currency') {
      try {
        return new Intl.NumberFormat(undefined, {
          style: 'currency', currency: String(currency || 'USD').toUpperCase(),
          maximumFractionDigits: decimals == null ? 2 : decimals
        }).format(n);
      } catch (e) { return '$' + n.toFixed(decimals == null ? 2 : decimals); }
    }
    if (format === 'percent') return (n <= 1 && n >= -1 ? n * 100 : n).toFixed(decimals == null ? 1 : decimals) + '%';
    if (format === 'compact') return abbr(n);
    if (decimals != null) return n.toFixed(decimals);
    return abbr(n);
  }

  function buildRows(data, xKey, series) {
    var rows = Array.isArray(data) ? data.filter(function (r) { return r && typeof r === 'object'; }) : [];
    var keys = Object.keys(rows[0] || {});
    var x = xKey || keys.filter(function (k) { return !isNum(rows[0][k]); })[0] || keys[0] || '';
    var s = (series && series.length ? series : keys.filter(function (k) {
      return k !== x && rows.some(function (r) { return isNum(r[k]); });
    }));
    return { rows: rows, x: x, series: s.slice(0, 6) };
  }

  function svgShell(W, H, inner) {
    return '<svg class="gui-chart-svg" viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="xMidYMid meet" role="img">' + inner + '</svg>';
  }

  function axes(W, H, pad, min, max, format, currency, decimals) {
    var out = '';
    var ticks = 5;
    for (var i = 0; i <= ticks; i++) {
      var value = min + (max - min) * i / ticks;
      var y = pad.top + (H - pad.top - pad.bottom) * (1 - i / ticks);
      out += '<line x1="' + pad.left + '" y1="' + y.toFixed(1) + '" x2="' + (W - pad.right) + '" y2="' + y.toFixed(1) + '" class="gui-chart-grid"/>';
      out += '<text x="' + (pad.left - 8) + '" y="' + (y + 3.5).toFixed(1) + '" class="gui-chart-axis" text-anchor="end">' + esc(fmtValue(value, format, currency, decimals)) + '</text>';
    }
    return out;
  }

  function xLabels(W, H, pad, categories) {
    if (!categories.length) return '';
    var innerW = W - pad.left - pad.right;
    var step = innerW / Math.max(1, categories.length - 1);
    var every = Math.ceil(categories.length / 12);
    var out = '';
    categories.forEach(function (label, i) {
      if (i % every !== 0) return;
      var x = pad.left + step * i;
      var text = String(label == null ? '' : label);
      if (text.length > 12) text = text.slice(0, 11) + '…';
      out += '<text x="' + x.toFixed(1) + '" y="' + (H - pad.bottom + 18) + '" class="gui-chart-axis" text-anchor="middle">' + esc(text) + '</text>';
    });
    return out;
  }

  function legend(series) {
    if (series.length <= 1) return null;
    return h('div', { cls: 'gui-chart-legend' }, series.map(function (name, i) {
      return h('span', { cls: 'gui-chart-legend-item' }, [
        h('span', { cls: 'gui-chart-dot', style: { background: SERIES_COLORS[i % SERIES_COLORS.length] } }),
        t(name)
      ]);
    }));
  }

  function barChart(W, H, data, stacked, format, currency, decimals, anim) {
    var pad = { left: 56, right: 16, top: 18, bottom: 30 };
    var max = 0, min = 0;
    data.rows.forEach(function (row) {
      if (stacked) {
        var sumPos = 0, sumNeg = 0;
        data.series.forEach(function (s) { var v = Number(row[s]) || 0; if (v >= 0) sumPos += v; else sumNeg += v; });
        max = Math.max(max, sumPos); min = Math.min(min, sumNeg);
      } else {
        data.series.forEach(function (s) { var v = Number(row[s]) || 0; max = Math.max(max, v); min = Math.min(min, v); });
      }
    });
    if (max === min) max = min + 1;
    if (max > 0) max = max * 1.08;
    if (min < 0) min = min * 1.08;
    var plotW = W - pad.left - pad.right, plotH = H - pad.top - pad.bottom;
    var y = function (v) { return pad.top + plotH * (1 - (v - min) / (max - min)); };
    var band = plotW / Math.max(1, data.rows.length);
    var groupW = band * 0.68;
    var barW = stacked ? groupW : groupW / Math.max(1, data.series.length);
    var inner = axes(W, H, pad, min, max, format, currency, decimals);
    var barIndex = 0;
    var nextHeights = [];
    data.rows.forEach(function (row, i) {
      var baseX = pad.left + band * i + (band - groupW) / 2;
      var accPos = 0, accNeg = 0;
      data.series.forEach(function (s, si) {
        var v = Number(row[s]) || 0;
        var x0 = baseX + (stacked ? 0 : barW * si);
        var y0, barH;
        if (stacked) {
          var start = v >= 0 ? accPos : accNeg;
          var end = start + v;
          y0 = y(Math.max(start, end)); barH = Math.abs(y(start) - y(end));
          if (v >= 0) accPos = end; else accNeg = end;
        } else {
          y0 = y(Math.max(0, v)); barH = Math.abs(y(v) - y(0));
        }
        var paintH = Math.max(0.5, barH);
        var prevH = anim && anim.prev ? Number(anim.prev[barIndex]) || 0 : 0;
        nextHeights.push(paintH);
        inner += '<rect class="gui-chart-bar" x="' + x0.toFixed(1) + '" y="' + y0.toFixed(1) + '" width="' + Math.max(1, barW - 2).toFixed(1) + '" height="' + paintH.toFixed(1) + '" rx="3" fill="' + SERIES_COLORS[si % SERIES_COLORS.length] + '" opacity="0.92" style="' + barAnimStyle(prevH, paintH, barIndex, v >= 0) + '"><title>' + esc(String(row[data.x])) + ' · ' + esc(s) + ': ' + esc(fmtValue(v, format, currency, decimals)) + '</title></rect>';
        barIndex++;
      });
    });
    if (anim) anim.next = nextHeights;
    inner += xLabels(W, H, pad, data.rows.map(function (r) { return r[data.x]; }));
    return svgShell(W, H, inner);
  }

  function lineChart(W, H, data, area, format, currency, decimals) {
    var pad = { left: 56, right: 16, top: 18, bottom: 30 };
    var max = 0, min = 0;
    data.rows.forEach(function (row) {
      data.series.forEach(function (s) { var v = Number(row[s]) || 0; max = Math.max(max, v); min = Math.min(min, v); });
    });
    if (max === min) max = min + 1;
    if (max > 0) max = max * 1.08;
    if (min < 0) min = min * 1.08;
    var plotW = W - pad.left - pad.right, plotH = H - pad.top - pad.bottom;
    var y = function (v) { return pad.top + plotH * (1 - (v - min) / (max - min)); };
    var x = function (i) { return pad.left + (data.rows.length <= 1 ? plotW / 2 : plotW * i / (data.rows.length - 1)); };
    var inner = axes(W, H, pad, min, max, format, currency, decimals);
    data.series.forEach(function (s, si) {
      var points = data.rows.map(function (row, i) { return { x: x(i), y: y(Number(row[s]) || 0), v: Number(row[s]) || 0 }; });
      var line = points.map(function (p) { return p.x.toFixed(1) + ',' + p.y.toFixed(1); }).join(' ');
      if (area && points.length) {
        var zero = y(Math.max(min, 0));
        inner += '<polygon points="' + points[0].x.toFixed(1) + ',' + zero.toFixed(1) + ' ' + line + ' ' + points[points.length - 1].x.toFixed(1) + ',' + zero.toFixed(1) + '" fill="' + SERIES_COLORS[si % SERIES_COLORS.length] + '" opacity="0.14"/>';
      }
      inner += '<polyline class="gui-chart-line" points="' + line + '" fill="none" stroke="' + SERIES_COLORS[si % SERIES_COLORS.length] + '" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>';
      points.forEach(function (p, i) {
        inner += '<circle class="gui-chart-point" cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="2.8" fill="' + SERIES_COLORS[si % SERIES_COLORS.length] + '"><title>' + esc(String(data.rows[i][data.x])) + ' · ' + esc(s) + ': ' + esc(fmtValue(p.v, format, currency, decimals)) + '</title></circle>';
      });
    });
    inner += xLabels(W, H, pad, data.rows.map(function (r) { return r[data.x]; }));
    return svgShell(W, H, inner);
  }

  function pieChart(W, H, data, donut, format, currency, decimals) {
    var values = data.rows.map(function (row) { return Math.max(0, Number(row[data.series[0]]) || 0); });
    var total = values.reduce(function (a, b) { return a + b; }, 0);
    var cx = W / 2, cy = H / 2, r = Math.min(W, H) / 2 - 26;
    var innerR = donut ? r * 0.58 : 0;
    var angle = -Math.PI / 2;
    var inner = '';
    values.forEach(function (v, i) {
      if (total <= 0) return;
      var sweep = v / total * Math.PI * 2;
      var end = angle + sweep;
      var large = sweep > Math.PI ? 1 : 0;
      var x0 = cx + r * Math.cos(angle), y0 = cy + r * Math.sin(angle);
      var x1 = cx + r * Math.cos(end), y1 = cy + r * Math.sin(end);
      var path;
      if (donut) {
        var ix1 = cx + innerR * Math.cos(end), iy1 = cy + innerR * Math.sin(end);
        var ix0 = cx + innerR * Math.cos(angle), iy0 = cy + innerR * Math.sin(angle);
        path = 'M' + x0 + ' ' + y0 + 'A' + r + ' ' + r + ' 0 ' + large + ' 1 ' + x1 + ' ' + y1 +
          'L' + ix1 + ' ' + iy1 + 'A' + innerR + ' ' + innerR + ' 0 ' + large + ' 0 ' + ix0 + ' ' + iy0 + 'Z';
      } else {
        path = 'M' + cx + ' ' + cy + 'L' + x0 + ' ' + y0 + 'A' + r + ' ' + r + ' 0 ' + large + ' 1 ' + x1 + ' ' + y1 + 'Z';
      }
      inner += '<path data-pie="' + i + '" class="gui-chart-slice" d="' + path + '" fill="' + SERIES_COLORS[i % SERIES_COLORS.length] + '" opacity="0.94"><title>' + esc(String(data.rows[i][data.x])) + ': ' + esc(fmtValue(v, format, currency, decimals)) + '</title></path>';
      angle = end;
    });
    if (donut && total > 0) {
      inner += '<text x="' + cx + '" y="' + (cy + 5) + '" text-anchor="middle" class="gui-chart-total">' + esc(fmtValue(total, format, currency, decimals)) + '</text>';
    }
    return svgShell(W, H, inner);
  }

  function scatterChart(W, H, data, format, currency, decimals) {
    var pad = { left: 56, right: 16, top: 18, bottom: 30 };
    var xs = data.rows.map(function (r) { return Number(r[data.x]); }).filter(isFinite);
    var ys = [];
    data.rows.forEach(function (r) { data.series.forEach(function (s) { if (isNum(r[s])) ys.push(r[s]); }); });
    var minX = xs.length ? Math.min.apply(null, xs) : 0, maxX = xs.length ? Math.max.apply(null, xs) : 1;
    var minY = ys.length ? Math.min.apply(null, ys) : 0, maxY = ys.length ? Math.max.apply(null, ys) : 1;
    if (minX === maxX) maxX = minX + 1;
    if (minY === maxY) maxY = minY + 1;
    var plotW = W - pad.left - pad.right, plotH = H - pad.top - pad.bottom;
    var px = function (v) { return pad.left + plotW * (v - minX) / (maxX - minX); };
    var py = function (v) { return pad.top + plotH * (1 - (v - minY) / (maxY - minY)); };
    var inner = axes(W, H, pad, minY, maxY, format, currency, decimals);
    data.series.forEach(function (s, si) {
      data.rows.forEach(function (row, i) {
        if (!isNum(Number(row[data.x])) || !isNum(row[s])) return;
        inner += '<circle cx="' + px(Number(row[data.x])).toFixed(1) + '" cy="' + py(row[s]).toFixed(1) + '" r="4" fill="' + SERIES_COLORS[si % SERIES_COLORS.length] + '" opacity="0.85"><title>' + esc(String(row[data.x])) + ', ' + esc(s) + ': ' + esc(fmtValue(row[s], format, currency, decimals)) + '</title></circle>';
      });
    });
    return svgShell(W, H, inner);
  }

  /* 双轴组合图：柱状（左轴）+ 折线（右轴），柱体带弹簧动画 */
  function comboChart(W, H, rows, xKey, barSeries, lineSeries, anim) {
    var pad = { left: 52, right: 52, top: 18, bottom: 30 };
    var plotW = W - pad.left - pad.right, plotH = H - pad.top - pad.bottom;
    var lmin = 0, lmax = 0, rmin = 0, rmax = 0;
    rows.forEach(function (row) {
      barSeries.forEach(function (s) { var v = toNum(row[s]) || 0; lmin = Math.min(lmin, v); lmax = Math.max(lmax, v); });
      lineSeries.forEach(function (s) { var v = toNum(row[s]) || 0; rmin = Math.min(rmin, v); rmax = Math.max(rmax, v); });
    });
    var lTop = lmax > 0 ? lmax * 1.12 : 0;
    var lBottom = lmin < 0 ? lmin * 1.12 : 0;
    if (lTop === lBottom) lTop = lBottom + 1;
    var rTop = rmax > 0 ? rmax * 1.12 : 1;
    var rBottom = rmin < 0 ? rmin * 1.12 : 0;
    if (rTop === rBottom) rTop = rBottom + 1;
    var yL = function (v) { return pad.top + plotH * (1 - (v - lBottom) / (lTop - lBottom)); };
    var yR = function (v) { return pad.top + plotH * (1 - (v - rBottom) / (rTop - rBottom)); };
    var inner = gridTicks(W, H, pad, lBottom, lTop, 'compact', null, null, rBottom, rTop, 'compact', null, null);
    if (lBottom < 0 && lTop > 0) {
      inner += '<line x1="' + pad.left + '" y1="' + yL(0).toFixed(1) + '" x2="' + (W - pad.right) + '" y2="' + yL(0).toFixed(1) + '" class="gui-chart-zero"/>';
    }
    var band = plotW / Math.max(1, rows.length);
    var groupW = band * 0.54;
    var barW = groupW / Math.max(1, barSeries.length);
    var barIndex = 0;
    var nextHeights = [];
    rows.forEach(function (row, i) {
      var baseX = pad.left + band * i + (band - groupW) / 2;
      barSeries.forEach(function (s, si) {
        var v = toNum(row[s]) || 0;
        var x0 = baseX + barW * si;
        var zero = yL(0);
        var top = yL(Math.max(0, v));
        var h = Math.abs(yL(v) - zero);
        var paintH = Math.max(0.5, h);
        var prevH = anim && anim.prev ? Number(anim.prev[barIndex]) || 0 : 0;
        nextHeights.push(paintH);
        inner += '<rect class="gui-chart-bar" x="' + x0.toFixed(1) + '" y="' + top.toFixed(1) + '" width="' + Math.max(1, barW - 2).toFixed(1) + '" height="' + paintH.toFixed(1) + '" rx="4" fill="' + SERIES_COLORS[si % SERIES_COLORS.length] + '" style="' + barAnimStyle(prevH, paintH, barIndex, v >= 0) + '"><title>' + esc(String(row[xKey])) + ' · ' + esc(s) + ': ' + esc(smartValue(v)) + '</title></rect>';
        barIndex++;
      });
      if (barSeries.length === 1 && rows.length <= 10) {
        var v0 = toNum(row[barSeries[0]]) || 0;
        var endY = yL(v0);
        var labelY = v0 >= 0 ? endY - 6 : endY + 13;
        labelY = Math.max(pad.top + 8, Math.min(H - pad.bottom - 2, labelY));
        inner += '<text class="gui-chart-value" x="' + (pad.left + band * (i + 0.5)).toFixed(1) + '" y="' + labelY.toFixed(1) + '" text-anchor="middle" fill="' + SERIES_COLORS[0] + '">' + esc(smartValue(v0)) + '</text>';
      }
    });
    lineSeries.forEach(function (s, li) {
      var color = SERIES_COLORS[(barSeries.length + li) % SERIES_COLORS.length];
      var pts = rows.map(function (row, i) {
        return { x: pad.left + band * (i + 0.5), y: yR(toNum(row[s]) || 0), v: toNum(row[s]) || 0 };
      });
      var line = pts.map(function (p) { return p.x.toFixed(1) + ',' + p.y.toFixed(1); }).join(' ');
      inner += '<polyline class="gui-chart-line" points="' + line + '" fill="none" stroke="' + color + '" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>';
      pts.forEach(function (p, i) {
        inner += '<circle class="gui-chart-point" cx="' + p.x.toFixed(1) + '" cy="' + p.y.toFixed(1) + '" r="3.2" fill="' + color + '" stroke="var(--gui-surface)" stroke-width="1.5"><title>' + esc(String(rows[i][xKey])) + ' · ' + esc(s) + ': ' + esc(smartValue(p.v)) + '</title></circle>';
      });
    });
    inner += bandLabels(W, H, pad, rows.map(function (r) { return r[xKey]; }));
    if (anim) anim.next = nextHeights;
    return svgShell(W, H, inner);
  }

  /* K 线图：OHLC 蜡烛 + 均线 + 最新价标签 */
  function candleChart(W, H, rows, xKey, oKey, hKey, lKey, cKey, periods) {
    var pad = { left: 8, right: 58, top: 16, bottom: 30 };
    var plotW = W - pad.left - pad.right, plotH = H - pad.top - pad.bottom;
    var closes = rows.map(function (r) { return toNum(r[cKey]); });
    var maSeries = periods.map(function (p, i) {
      return { period: p, values: moveAvg(closes, p), color: MA_COLORS[i % MA_COLORS.length] };
    });
    var min = Infinity, max = -Infinity;
    rows.forEach(function (r) {
      var lo = toNum(r[lKey]), hi = toNum(r[hKey]);
      if (lo != null) min = Math.min(min, lo);
      if (hi != null) max = Math.max(max, hi);
    });
    maSeries.forEach(function (m) {
      m.values.forEach(function (v) { if (v != null) { min = Math.min(min, v); max = Math.max(max, v); } });
    });
    if (!isFinite(min) || !isFinite(max)) { min = 0; max = 1; }
    if (max === min) max = min + 1;
    var padV = (max - min) * 0.06;
    min -= padV; max += padV;
    var y = function (v) { return pad.top + plotH * (1 - (v - min) / (max - min)); };
    var band = plotW / Math.max(1, rows.length);
    var bodyW = Math.max(1.5, Math.min(12, band * 0.62));
    var inner = '';
    var ticks = 4;
    for (var t = 0; t <= ticks; t++) {
      var frac = t / ticks;
      var gy = pad.top + plotH * (1 - frac);
      inner += '<line x1="' + pad.left + '" y1="' + gy.toFixed(1) + '" x2="' + (W - pad.right) + '" y2="' + gy.toFixed(1) + '" class="gui-chart-grid"/>';
      inner += '<text x="' + (W - pad.right + 8) + '" y="' + (gy + 3.5).toFixed(1) + '" class="gui-chart-axis" text-anchor="start">' + esc(priceLabel(min + (max - min) * frac)) + '</text>';
    }
    rows.forEach(function (row, i) {
      var o = toNum(row[oKey]), h = toNum(row[hKey]), l = toNum(row[lKey]), c = toNum(row[cKey]);
      if (o == null || h == null || l == null || c == null) return;
      var cx = pad.left + band * (i + 0.5);
      var up = c >= o;
      var color = up ? 'var(--gui-chart-4)' : 'var(--gui-chart-3)';
      inner += '<line class="gui-chart-wick" x1="' + cx.toFixed(1) + '" y1="' + y(h).toFixed(1) + '" x2="' + cx.toFixed(1) + '" y2="' + y(l).toFixed(1) + '" stroke="' + color + '" stroke-width="1"/>';
      var bodyTop = y(Math.max(o, c)), bodyH = Math.max(1, Math.abs(y(o) - y(c)));
      inner += '<rect class="gui-chart-candle" x="' + (cx - bodyW / 2).toFixed(1) + '" y="' + bodyTop.toFixed(1) + '" width="' + bodyW.toFixed(1) + '" height="' + bodyH.toFixed(1) + '" rx="1" fill="' + color + '"><title>' + esc(String(row[xKey])) + ' · 开 ' + esc(priceLabel(o)) + ' 高 ' + esc(priceLabel(h)) + ' 低 ' + esc(priceLabel(l)) + ' 收 ' + esc(priceLabel(c)) + '</title></rect>';
    });
    maSeries.forEach(function (m) {
      var pts = [];
      m.values.forEach(function (v, i) {
        if (v != null) pts.push({ x: pad.left + band * (i + 0.5), y: y(v) });
      });
      if (pts.length < 2) return;
      var line = pts.map(function (p) { return p.x.toFixed(1) + ',' + p.y.toFixed(1); }).join(' ');
      inner += '<polyline class="gui-chart-ma-line" points="' + line + '" fill="none" stroke="' + m.color + '" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round"/>';
    });
    var last = rows[rows.length - 1];
    var lastClose = last ? toNum(last[cKey]) : null;
    if (lastClose != null) {
      var lastUp = toNum(last[oKey]) == null || lastClose >= toNum(last[oKey]);
      var tagColor = lastUp ? 'var(--gui-chart-4)' : 'var(--gui-chart-3)';
      var ty = y(lastClose);
      inner += '<line class="gui-chart-guide" x1="' + pad.left + '" y1="' + ty.toFixed(1) + '" x2="' + (W - pad.right) + '" y2="' + ty.toFixed(1) + '"/>';
      inner += '<rect x="' + (W - pad.right + 2) + '" y="' + (ty - 9).toFixed(1) + '" width="' + (pad.right - 4) + '" height="18" rx="4" fill="' + tagColor + '"/>';
      inner += '<text class="gui-chart-tag" x="' + (W - pad.right + 2 + (pad.right - 4) / 2).toFixed(1) + '" y="' + (ty + 3.5).toFixed(1) + '" text-anchor="middle">' + esc(lastClose.toFixed(2)) + '</text>';
    }
    inner += bandLabels(W, H, pad, rows.map(function (r) { return r[xKey]; }));
    return {
      svg: svgShell(W, H, inner),
      ma: maSeries.map(function (m) {
        var lastV = null;
        for (var i = m.values.length - 1; i >= 0; i--) { if (m.values[i] != null) { lastV = m.values[i]; break; } }
        return { name: 'MA' + m.period, value: lastV == null ? '—' : lastV.toFixed(2), color: m.color };
      })
    };
  }

  function chartSeq(ctx) {
    if (!ctx) return 0;
    ctx.chartSeq = (ctx.chartSeq || 0) + 1;
    return ctx.chartSeq;
  }

  function animMap(ctx) {
    if (!ctx) return null;
    ctx.runtime = ctx.runtime || {};
    return ctx.runtime.chartAnim || (ctx.runtime.chartAnim = {});
  }

  function legendEntries(items) {
    return h('div', { cls: 'gui-chart-legend' }, items.map(function (it) {
      return h('span', { cls: 'gui-chart-legend-item' }, [
        h('span', { cls: 'gui-chart-dot', style: { background: it.color } }),
        h('span', {}, [t(it.name + (it.value != null ? ' ' + it.value : ''))])
      ]);
    }));
  }

  function percentSlice(rows, lo, hi) {
    var n = rows.length;
    if (n <= 2 || (lo <= 0 && hi >= 100)) return rows;
    var from = clampNum(Math.floor(lo / 100 * (n - 1)), 0, n - 1);
    var to = clampNum(Math.ceil(hi / 100 * (n - 1)), from + 1, n - 1);
    return rows.slice(from, to + 1);
  }

  function chartGeometry(type, W, H, data) {
    var pad = { left: 56, right: 16, top: 18, bottom: 30 };
    var plotW = W - pad.left - pad.right;
    var n = data.rows.length;
    if (!n) return null;
    if (type === 'combo' || type === 'candle') {
      var gp = type === 'combo'
        ? { left: 52, right: 52, top: 18, bottom: 30 }
        : { left: 8, right: 58, top: 16, bottom: 30 };
      var pw = W - gp.left - gp.right;
      var bd = pw / Math.max(1, n);
      return {
        pad: gp,
        hit: function (px) {
          var i = clampNum(Math.floor((px - gp.left) / bd), 0, n - 1);
          return { index: i, x: gp.left + bd * (i + 0.5) };
        }
      };
    }
    if (type === 'bar') {
      var band = plotW / Math.max(1, n);
      return {
        pad: pad,
        hit: function (px) {
          var i = clampNum(Math.floor((px - pad.left) / band), 0, n - 1);
          return { index: i, x: pad.left + band * (i + 0.5) };
        }
      };
    }
    if (type === 'scatter') {
      var xs = data.rows.map(function (r) { return Number(r[data.x]); });
      var minX = Math.min.apply(null, xs), maxX = Math.max.apply(null, xs);
      if (!isFinite(minX) || !isFinite(maxX)) return null;
      if (minX === maxX) maxX = minX + 1;
      return {
        pad: pad,
        hit: function (px) {
          var best = 0, dist = Infinity;
          for (var i = 0; i < n; i++) {
            var cx = pad.left + plotW * (xs[i] - minX) / (maxX - minX);
            if (Math.abs(cx - px) < dist) { dist = Math.abs(cx - px); best = i; }
          }
          return { index: best, x: pad.left + plotW * (xs[best] - minX) / (maxX - minX) };
        }
      };
    }
    return {
      pad: pad,
      hit: function (px) {
        var i = n <= 1 ? 0 : clampNum(Math.round((px - pad.left) / plotW * (n - 1)), 0, n - 1);
        return { index: i, x: n <= 1 ? pad.left + plotW / 2 : pad.left + plotW * i / (n - 1) };
      }
    };
  }

  function chartZoom(ctx, seq, loB, hiB, tag) {
    var read = null, write = null;
    if (loB && hiB) {
      read = function () {
        var lo = Number(loB.value), hi = Number(hiB.value);
        return [clampNum(isFinite(lo) ? lo : 0, 0, 100), clampNum(isFinite(hi) ? hi : 100, 0, 100)];
      };
      write = function (lo, hi) {
        loB.set(lo);
        hiB.set(hi);
        if (ctx && ctx.schedule) ctx.schedule(60);
      };
    } else if (ctx && ctx.runtime) {
      ctx.runtime.chartZoom = ctx.runtime.chartZoom || {};
      var key = 'z' + seq + ':' + tag;
      var slot = ctx.runtime.chartZoom[key] || (ctx.runtime.chartZoom[key] = { lo: 0, hi: 100 });
      read = function () { return [slot.lo, slot.hi]; };
      write = function (lo, hi) {
        slot.lo = lo;
        slot.hi = hi;
        if (ctx.schedule) ctx.schedule(60);
      };
    }
    return read ? { read: read, write: write } : null;
  }

  function attachChartInteractions(el, opts) {
    var svg = el.querySelector('.gui-chart-svg');
    var tip = el.querySelector('.gui-chart-tip');
    if (!svg || !tip || !opts.geom) return null;
    var ns = 'http://www.w3.org/2000/svg';
    var guide = document.createElementNS(ns, 'line');
    guide.setAttribute('class', 'gui-chart-hover-guide');
    guide.setAttribute('y1', opts.geom.pad.top.toFixed(1));
    guide.setAttribute('y2', (opts.H - opts.geom.pad.bottom).toFixed(1));
    guide.style.opacity = '0';
    svg.appendChild(guide);

    function hide() {
      guide.style.opacity = '0';
      tip.style.opacity = '0';
    }

    function show(ev) {
      var rect = svg.getBoundingClientRect();
      if (!rect.width) return;
      var hit = opts.geom.hit((ev.clientX - rect.left) / rect.width * opts.W);
      var row = hit && opts.rows[hit.index];
      if (!row) return;
      guide.setAttribute('x1', hit.x.toFixed(1));
      guide.setAttribute('x2', hit.x.toFixed(1));
      guide.style.opacity = '1';
      while (tip.firstChild) tip.removeChild(tip.firstChild);
      var head = document.createElement('div');
      head.className = 'gui-chart-tip-x';
      head.textContent = String(row[opts.xKey] == null ? '' : row[opts.xKey]);
      tip.appendChild(head);
      (opts.tip ? opts.tip(row) : []).forEach(function (it) {
        var line = document.createElement('div');
        line.className = 'gui-chart-tip-row';
        var dot = document.createElement('i');
        dot.style.background = it.color;
        var name = document.createElement('span');
        name.className = 'gui-chart-tip-name';
        name.textContent = it.name;
        var value = document.createElement('b');
        value.textContent = it.value;
        line.appendChild(dot);
        line.appendChild(name);
        line.appendChild(value);
        tip.appendChild(line);
      });
      var tw = tip.offsetWidth || 110;
      var cx = hit.x / opts.W * rect.width;
      tip.style.left = clampNum(cx, tw / 2 + 4, rect.width - tw / 2 - 4) + 'px';
      tip.style.opacity = '1';
    }

    function wheel(ev) {
      if (!opts.zoom) return;
      var rect = svg.getBoundingClientRect();
      if (!rect.width) return;
      ev.preventDefault();
      var p = clampNum((ev.clientX - rect.left) / rect.width, 0, 1);
      var win = opts.zoom.read();
      var span = win[1] - win[0];
      if (!(span > 0)) return;
      var next = clampNum(span * (ev.deltaY > 0 ? 1.18 : 1 / 1.18), 4, 100);
      var center = win[0] + span * p;
      var lo = center - next * p, hi = lo + next;
      if (lo < 0) { lo = 0; hi = next; }
      if (hi > 100) { hi = 100; lo = 100 - next; }
      lo = Math.round(lo * 10) / 10;
      hi = Math.round(hi * 10) / 10;
      if (hi - lo < 3) return;
      opts.zoom.write(lo, hi);
    }

    svg.addEventListener('pointermove', show);
    svg.addEventListener('pointerleave', hide);
    svg.addEventListener('wheel', wheel, { passive: false });
    return function () {
      svg.removeEventListener('pointermove', show);
      svg.removeEventListener('pointerleave', hide);
      svg.removeEventListener('wheel', wheel);
    };
  }

  function attachPieInteractions(el, opts) {
    var svg = el.querySelector('.gui-chart-svg');
    var tip = el.querySelector('.gui-chart-tip');
    if (!svg || !tip) return null;
    var slices = svg.querySelectorAll('[data-pie]');
    if (!slices.length) return null;
    var total = 0;
    opts.values.forEach(function (v) { total += Math.max(0, v); });

    function hide() {
      for (var i = 0; i < slices.length; i++) slices[i].style.opacity = '';
      tip.style.opacity = '0';
    }

    function show(ev) {
      var target = ev.target;
      var path = target && target.closest ? target.closest('[data-pie]') : null;
      if (!path) { hide(); return; }
      var idx = Number(path.getAttribute('data-pie'));
      var row = opts.rows[idx];
      if (!row) return;
      for (var i = 0; i < slices.length; i++) slices[i].style.opacity = i === idx ? '1' : '0.45';
      while (tip.firstChild) tip.removeChild(tip.firstChild);
      var head = document.createElement('div');
      head.className = 'gui-chart-tip-x';
      head.textContent = String(row[opts.xKey] == null ? '' : row[opts.xKey]);
      tip.appendChild(head);
      var line = document.createElement('div');
      line.className = 'gui-chart-tip-row';
      var dot = document.createElement('i');
      dot.style.background = SERIES_COLORS[idx % SERIES_COLORS.length];
      var name = document.createElement('span');
      name.className = 'gui-chart-tip-name';
      name.textContent = opts.series[0] || '值';
      var value = document.createElement('b');
      value.textContent = fmtValue(opts.values[idx] || 0, opts.format, opts.currency, null);
      line.appendChild(dot);
      line.appendChild(name);
      line.appendChild(value);
      tip.appendChild(line);
      if (total > 0) {
        var pct = document.createElement('div');
        pct.className = 'gui-chart-tip-row';
        var pname = document.createElement('span');
        pname.className = 'gui-chart-tip-name';
        pname.textContent = '占比';
        var pval = document.createElement('b');
        pval.textContent = (opts.values[idx] / total * 100).toFixed(1) + '%';
        pct.appendChild(pname);
        pct.appendChild(pval);
        tip.appendChild(pct);
      }
      var wrapRect = el.getBoundingClientRect();
      var svgRect = svg.getBoundingClientRect();
      var tw = tip.offsetWidth || 110;
      var left = ev.clientX - wrapRect.left;
      var top = ev.clientY - wrapRect.top - 34;
      tip.style.left = clampNum(left, tw / 2 + 4, svgRect.width - tw / 2 - 4) + 'px';
      tip.style.top = Math.max(2, top) + 'px';
      tip.style.opacity = '1';
    }

    svg.addEventListener('pointermove', show);
    svg.addEventListener('pointerleave', hide);
    return function () {
      svg.removeEventListener('pointermove', show);
      svg.removeEventListener('pointerleave', hide);
    };
  }

  C.Chart = function (args, ctx) {
    var type = U.arg(args, 0) || 'bar';
    var full = buildRows(G.plain(args[1]), U.arg(args, 2), U.arr(args[3]));
    var format = U.arg(args, 4);
    var currency = U.arg(args, 5);
    var stacked = U.truthy(args[6]);
    var height = U.numArg(U.arg(args, 7), 260) || 260;
    var W = 640, H = Math.max(140, Math.min(720, height));
    if (!full.rows.length) return h('div', { cls: 'gui-chart-empty' }, [t('暂无数据')]);
    var seq = chartSeq(ctx);
    var zoomable = type === 'line' || type === 'area' || type === 'bar' || type === 'scatter';
    var zoom = zoomable ? chartZoom(ctx, seq, U.bindArg(args[8]), U.bindArg(args[9]), full.x + ':' + full.series.join(',')) : null;
    var data = full;
    if (zoom) {
      var win = zoom.read();
      data = { rows: percentSlice(full.rows, win[0], win[1]), x: full.x, series: full.series };
    }
    var svg, geom = null, pie = null;
    if (type === 'line' || type === 'area') {
      svg = lineChart(W, H, data, type === 'area', format, currency);
      geom = chartGeometry('line', W, H, data);
    } else if (type === 'pie' || type === 'donut') {
      svg = pieChart(W, H, data, type === 'donut', format, currency);
      pie = {
        rows: data.rows,
        xKey: data.x,
        series: data.series,
        format: format,
        currency: currency,
        values: data.rows.map(function (row) { return Math.max(0, Number(row[data.series[0]]) || 0); })
      };
    } else if (type === 'scatter') {
      svg = scatterChart(W, H, data, format, currency);
      geom = chartGeometry('scatter', W, H, data);
    } else {
      var map = animMap(ctx);
      var key = 'bar:' + seq + ':' + data.x + ':' + data.series.join(',');
      var anim = { prev: map && map[key] };
      svg = barChart(W, H, data, stacked, format, currency, null, anim);
      if (map) map[key] = anim.next;
      geom = chartGeometry('bar', W, H, data);
    }
    var interactive = (!!geom || !!pie) && typeof document !== 'undefined';
    var wrap = h('div', {
      cls: 'gui-chart' + (zoom ? ' gui-chart-zoomable' : '') + (interactive ? ' gui-chart-hoverable' : '')
    }, [
      raw(svg),
      interactive ? h('div', { cls: 'gui-chart-tip' }, []) : null,
      legend(data.series)
    ]);
    if (interactive) {
      wrap.ref = function (el) {
        if (pie) return attachPieInteractions(el, pie);
        return attachChartInteractions(el, {
          W: W, H: H, geom: geom, rows: data.rows, xKey: data.x, zoom: zoom,
          tip: function (row) {
            return data.series.map(function (s, si) {
              return {
                name: s,
                value: fmtValue(Number(row[s]) || 0, format, currency, null),
                color: SERIES_COLORS[si % SERIES_COLORS.length]
              };
            });
          }
        });
      };
    }
    return wrap;
  };

  C.ComboChart = function (args, ctx) {
    var full = U.arr(args[0]).filter(function (r) { return r && typeof r === 'object'; });
    var xKey = U.str(args[1]);
    var bars = U.arr(args[2]).map(function (s) { return String(s); });
    var lines = U.arr(args[3]).map(function (s) { return String(s); });
    var height = U.numArg(U.arg(args, 4), 260) || 260;
    if (!full.length) return h('div', { cls: 'gui-chart-empty' }, [t('暂无数据')]);
    if (!xKey) {
      var keys = Object.keys(full[0] || {});
      xKey = keys[0] || '';
    }
    if (!bars.length && !lines.length) return h('div', { cls: 'gui-chart-empty' }, [t('暂无数据')]);
    var W = 640, H = Math.max(140, Math.min(720, height));
    var seq = chartSeq(ctx);
    var zoom = chartZoom(ctx, seq, U.bindArg(args[5]), U.bindArg(args[6]),
      'combo:' + xKey + ':' + bars.join(',') + ':' + lines.join(','));
    var rows = full;
    if (zoom) rows = percentSlice(full, zoom.read()[0], zoom.read()[1]);
    var map = animMap(ctx);
    var key = 'combo:' + seq + ':' + xKey + ':' + bars.join(',') + ':' + lines.join(',');
    var anim = { prev: map && map[key] };
    var svg = comboChart(W, H, rows, xKey, bars, lines, anim);
    if (map) map[key] = anim.next;
    var entries = [];
    bars.forEach(function (s, i) { entries.push({ name: s, color: SERIES_COLORS[i % SERIES_COLORS.length] }); });
    lines.forEach(function (s, i) { entries.push({ name: s, color: SERIES_COLORS[(bars.length + i) % SERIES_COLORS.length] }); });
    var interactive = typeof document !== 'undefined';
    var wrap = h('div', {
      cls: 'gui-chart gui-chart-combo' + (zoom ? ' gui-chart-zoomable' : '') + (interactive ? ' gui-chart-hoverable' : '')
    }, [
      raw(svg),
      interactive ? h('div', { cls: 'gui-chart-tip' }, []) : null,
      entries.length ? legendEntries(entries) : null
    ]);
    if (interactive) {
      wrap.ref = function (el) {
        return attachChartInteractions(el, {
          W: W, H: H, geom: chartGeometry('combo', W, H, { rows: rows }), rows: rows, xKey: xKey, zoom: zoom,
          tip: function (row) {
            var items = [];
            bars.forEach(function (s, i) {
              items.push({ name: s, value: smartValue(toNum(row[s]) || 0), color: SERIES_COLORS[i % SERIES_COLORS.length] });
            });
            lines.forEach(function (s, i) {
              items.push({ name: s, value: smartValue(toNum(row[s]) || 0), color: SERIES_COLORS[(bars.length + i) % SERIES_COLORS.length] });
            });
            return items;
          }
        });
      };
    }
    return wrap;
  };

  C.CandleChart = function (args, ctx) {
    var full = U.arr(args[0]).filter(function (r) { return r && typeof r === 'object'; });
    var xKey = U.str(args[1]) || 'date';
    var oKey = U.str(args[2]) || 'open';
    var hKey = U.str(args[3]) || 'high';
    var lKey = U.str(args[4]) || 'low';
    var cKey = U.str(args[5]) || 'close';
    var periods = U.arr(args[6]).map(function (p) { return Number(p); }).filter(function (p) { return isFinite(p) && p > 0; });
    var height = U.numArg(U.arg(args, 7), 280) || 280;
    if (!full.length) return h('div', { cls: 'gui-chart-empty' }, [t('暂无数据')]);
    var W = 640, H = Math.max(160, Math.min(720, height));
    var seq = chartSeq(ctx);
    var zoom = chartZoom(ctx, seq, U.bindArg(args[8]), U.bindArg(args[9]),
      'candle:' + xKey + ':' + oKey + ':' + cKey);
    var rows = full;
    if (zoom) rows = percentSlice(full, zoom.read()[0], zoom.read()[1]);
    var out = candleChart(W, H, rows, xKey, oKey, hKey, lKey, cKey, periods);
    var interactive = typeof document !== 'undefined';
    var wrap = h('div', {
      cls: 'gui-chart gui-chart-candle-wrap' + (zoom ? ' gui-chart-zoomable' : '') + (interactive ? ' gui-chart-hoverable' : '')
    }, [
      raw(out.svg),
      interactive ? h('div', { cls: 'gui-chart-tip' }, []) : null,
      out.ma.length ? legendEntries(out.ma) : null
    ]);
    if (interactive) {
      wrap.ref = function (el) {
        return attachChartInteractions(el, {
          W: W, H: H, geom: chartGeometry('candle', W, H, { rows: rows }), rows: rows, xKey: xKey, zoom: zoom,
          tip: function (row) {
            var o = toNum(row[oKey]), h2 = toNum(row[hKey]), l = toNum(row[lKey]), c = toNum(row[cKey]);
            var up = o == null || c == null ? true : c >= o;
            var color = up ? 'var(--gui-chart-4)' : 'var(--gui-chart-3)';
            return [
              { name: '开', value: o == null ? '—' : priceLabel(o), color: color },
              { name: '高', value: h2 == null ? '—' : priceLabel(h2), color: color },
              { name: '低', value: l == null ? '—' : priceLabel(l), color: color },
              { name: '收', value: c == null ? '—' : priceLabel(c), color: color }
            ];
          }
        });
      };
    }
    return wrap;
  };

  function hashColor(label) {
    var sum = 0;
    for (var i = 0; i < String(label).length; i++) sum = (sum * 31 + String(label).charCodeAt(i)) % 997;
    return SERIES_COLORS[sum % SERIES_COLORS.length];
  }

  function mapProjection(markers, W, H) {
    var pad = 34;
    var lats = markers.map(function (m) { return Number(m.lat); }).filter(isFinite);
    var lngs = markers.map(function (m) { return Number(m.lng); }).filter(isFinite);
    var minLat = Math.min.apply(null, lats.length ? lats : [0]);
    var maxLat = Math.max.apply(null, lats.length ? lats : [1]);
    var minLng = Math.min.apply(null, lngs.length ? lngs : [0]);
    var maxLng = Math.max.apply(null, lngs.length ? lngs : [1]);
    if (maxLat - minLat < 0.05) { minLat -= 0.03; maxLat += 0.03; }
    if (maxLng - minLng < 0.05) { minLng -= 0.03; maxLng += 0.03; }
    var spanLat = maxLat - minLat, spanLng = maxLng - minLng;
    var scale = Math.min((W - pad * 2) / spanLng, (H - pad * 2) / spanLat);
    var offsetX = (W - spanLng * scale) / 2, offsetY = (H - spanLat * scale) / 2;
    return {
      x: function (lng) { return offsetX + (Number(lng) - minLng) * scale; },
      y: function (lat) { return offsetY + (maxLat - Number(lat)) * scale; }
    };
  }

  C.Map = function (args, ctx) {
    var markers = U.arr(args[0]).map(function (m) {
      if (m && m.__node) return G.value(m, ctx);
      return m;
    }).map(function (m) {
      if (!m || !m.__marker) return m;
      return { label: m.label, lat: m.lat, lng: m.lng, description: m.description, category: m.category };
    }).filter(function (m) { return m && m.lat != null && m.lng != null; });
    var route = U.truthy(args[1]);
    var binding = U.bindArg(args[2]);
    var height = U.numArg(U.arg(args, 3), 300) || 300;
    var W = 640, H = Math.max(160, Math.min(640, height));
    if (!markers.length) return h('div', { cls: 'gui-map-empty' }, [t('暂无地点')]);
    var proj = mapProjection(markers, W, H);
    var current = String(G.plain(args[2]) == null ? '' : G.plain(args[2]));
    var nodes = [];
    nodes.push(h('rect', { attrs: { x: 0, y: 0, width: W, height: H, rx: 12, fill: 'var(--gui-map-bg)' } }));
    for (var gi = 1; gi < 4; gi++) {
      nodes.push(h('line', { attrs: { x1: 0, y1: H * gi / 4, x2: W, y2: H * gi / 4, stroke: 'var(--gui-map-grid)', 'stroke-width': 1, 'stroke-dasharray': '4 6' } }));
      nodes.push(h('line', { attrs: { x1: W * gi / 4, y1: 0, x2: W * gi / 4, y2: H, stroke: 'var(--gui-map-grid)', 'stroke-width': 1, 'stroke-dasharray': '4 6' } }));
    }
    if (route && markers.length > 1) {
      var points = markers.map(function (m) { return proj.x(m.lng).toFixed(1) + ',' + proj.y(m.lat).toFixed(1); }).join(' ');
      nodes.push(h('polyline', { attrs: { points: points, fill: 'none', stroke: 'var(--gui-accent)', 'stroke-width': 2, 'stroke-dasharray': '5 5', opacity: 0.55 } }));
    }
    var selectedMarker = null;
    var selectedLabel = '';
    markers.forEach(function (m, i) {
      var label = String(m.label == null ? '地点 ' + (i + 1) : m.label);
      var selected = current === label;
      if (selected) { selectedMarker = m; selectedLabel = label; }
      var color = m.category ? hashColor(m.category) : SERIES_COLORS[i % SERIES_COLORS.length];
      var kids = [h('circle', {
        attrs: {
          cx: proj.x(m.lng).toFixed(1), cy: proj.y(m.lat).toFixed(1), r: selected ? 9 : 6.5,
          fill: color, stroke: 'var(--gui-surface)', 'stroke-width': selected ? 3 : 2
        }
      }, [h('title', {}, [t(label + (m.description ? ' · ' + m.description : ''))])])];
      if (markers.length <= 14) {
        kids.push(h('text', {
          attrs: {
            x: proj.x(m.lng).toFixed(1), y: (proj.y(m.lat) + 20).toFixed(1),
            'text-anchor': 'middle', fill: 'var(--gui-muted)', 'font-size': 11
          }
        }, [t(label.length > 14 ? label.slice(0, 13) + '…' : label)]));
      }
      nodes.push(h('g', {
        attrs: { role: 'button', 'aria-label': label + (m.description ? ' · ' + m.description : '') },
        style: { cursor: 'pointer' },
        on: {
          click: function () {
            if (binding) binding.set(label);
            if (ctx && ctx.schedule) ctx.schedule();
          }
        }
      }, kids));
    });
    var detail = selectedMarker ? h('div', { cls: 'gui-map-detail' }, [
      h('div', { cls: 'gui-map-detail-head' }, [
        h('span', { cls: 'gui-map-detail-title' }, [t(selectedLabel)]),
        selectedMarker.category ? h('span', { cls: 'gui-map-detail-tag' }, [t(selectedMarker.category)]) : null
      ]),
      selectedMarker.description ? h('div', { cls: 'gui-map-detail-body' }, [t(selectedMarker.description)]) : null
    ]) : null;
    return h('div', { cls: 'gui-map' }, [h('svg', {
      attrs: { viewBox: '0 0 ' + W + ' ' + H, preserveAspectRatio: 'xMidYMid meet', role: 'img' },
      style: { width: '100%', height: 'auto', display: 'block' }
    }, nodes), detail]);
  };

  /* 供 Map 使用的标记描述；单独出现在 children 里会被忽略 */
  C.MapMarker = function (args) {
    return {
      __marker: true,
      label: U.str(args[0]),
      lat: U.numArg(U.arg(args, 1), NaN),
      lng: U.numArg(U.arg(args, 2), NaN),
      description: U.str(args[3]) || undefined,
      category: U.str(args[4]) || undefined
    };
  };
})(typeof globalThis !== 'undefined' ? globalThis : this);
