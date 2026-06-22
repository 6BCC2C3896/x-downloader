
/* ═══════════════════════════════════════════════════════════════════════════
   X Gallery — SPA frontend
   ═══════════════════════════════════════════════════════════════════════════ */

function _countFiles(u) {
  if (!_API_MODE) return u.files.length;
  return u.filesLoaded ? u.files.length : (u.count || 0);
}

function _mpath(u, f) {
  return _MEDIA_BASE
    ? (_MEDIA_BASE + '/' + encodeURIComponent(u.uid) + '/' + encodeURIComponent(f))
    : (encodeURIComponent(u.folder) + '/' + encodeURIComponent(f));
}

function _tpath(u, f) {
  return _THUMB_BASE + '/' + encodeURIComponent(u.uid) + '/' + encodeURIComponent(f);
}

function _fmtDate(ts) {
  var d = new Date(ts);
  return d.getFullYear() + '-'
    + String(d.getMonth()+1).padStart(2,'0') + '-'
    + String(d.getDate()).padStart(2,'0');
}

function _hesc(s) {
  return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

var currentUser = null;
var lbFiles = [];
var lbIdx = 0;
var _cardListScrollY = 0;

/* ── Favorites (收藏夹) ── */
var _FAV_KEY = 'xgallery_favorites_v1';
var _FAV_LAYOUT_KEY = 'xgallery_fav_layout';
var _favView = false;
var _favItems = [];
var _favLayout = (function () {
  try { return localStorage.getItem(_FAV_LAYOUT_KEY) === 'grouped' ? 'grouped' : 'flat'; }
  catch (e) { return 'flat'; }
})();

function _favLoad() {
  try { return JSON.parse(localStorage.getItem(_FAV_KEY)) || {}; }
  catch (e) { return {}; }
}
var _favCache = _favLoad();
function _favSave() {
  try { localStorage.setItem(_FAV_KEY, JSON.stringify(_favCache)); } catch (e) {}
  if (_API_MODE) {
    fetch('/api/favorites', {
      method: 'PUT',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(_favCache),
    }).catch(function () {});
  }
}
(function () {
  if (!_API_MODE) return;
  fetch('/api/favorites').then(function (r) { return r.json(); }).then(function (data) {
    if (data && typeof data === 'object') {
      _favCache = data;
      try { localStorage.setItem(_FAV_KEY, JSON.stringify(_favCache)); } catch (e) {}
      _updateFavBadge();
    }
  }).catch(function () {});
})();
function _favId(uid, f) { return (uid || '') + '\u0000' + f; }
function _isFav(uid, f) { return Object.prototype.hasOwnProperty.call(_favCache, _favId(uid, f)); }
function _favRecord(u, item) {
  return {
    uid: u.uid || '', folder: u.folder || '', screen: u.screen || '', display: u.display || '',
    f: item.f, t: item.t, ts: item.ts || 0, tid: item.tid || '', ht: item.ht ? 1 : 0
  };
}
function _favAdd(rec) { _favCache[_favId(rec.uid, rec.f)] = rec; _favSave(); _updateFavBadge(); }
function _favRemove(uid, f) { delete _favCache[_favId(uid, f)]; _favSave(); _updateFavBadge(); }
function _favList() {
  return Object.keys(_favCache).map(function (k) { return _favCache[k]; });
}
function _buildFavItems() {
  return _favList().map(function (rec) {
    var it = { f: rec.f, t: rec.t, ts: rec.ts, tid: rec.tid, ht: rec.ht };
    it._u = { uid: rec.uid, folder: rec.folder, screen: rec.screen, display: rec.display };
    return it;
  });
}
function _updateFavBadge() {
  var el = document.getElementById('fav-count');
  if (!el) return;
  var n = Object.keys(_favCache).length;
  el.textContent = n ? ' ' + n : '';
}
function _toggleFav(u, item, heartEl) {
  var on = _isFav(u.uid, item.f);
  if (on) _favRemove(u.uid, item.f);
  else _favAdd(_favRecord(u, item));
  if (heartEl) {
    heartEl.classList.toggle('on', !on);
    heartEl.classList.remove('heart-bounce');
    void heartEl.offsetWidth;
    heartEl.classList.add('heart-bounce');
  }
  if (_favView && on) {
    _favItems = _buildFavItems();
    if (_favItems.length === 0) { showFavorites(true); }
    else { _renderDetailGrid(); }
  }
  var lf = document.getElementById('lb-fav');
  if (lf && lbFiles[lbIdx] && lbFiles[lbIdx].f === item.f) {
    lf.classList.toggle('on', _isFav(u.uid, item.f));
    lf.classList.remove('heart-bounce');
    void lf.offsetWidth;
    lf.classList.add('heart-bounce');
  }
  _showFavPillToast(u, item, !on);
}

function _showFavPillToast(u, item, added) {
  if (_toastTimer) {
    clearTimeout(_toastTimer); _toastTimer = null;
    if (_toastCommit) { _toastCommit(); _toastCommit = null; }
  }
  var toast = document.getElementById('toast');
  var box = document.getElementById('toast-box');
  var cardEl = document.getElementById('toast-card');
  var pillEl = document.getElementById('toast-pill');

  cardEl.style.display = 'none'; cardEl.style.opacity = '';
  pillEl.style.display = 'flex'; pillEl.style.opacity = '0';
  box.style.display = 'flex'; box.style.transition = 'none';
  box.style.height = ''; box.style.borderRadius = '28px';
  toast.classList.remove('toast-in');
  toast.style.transition = ''; toast.style.transform = ''; toast.style.opacity = '';
  void toast.offsetWidth;

  document.getElementById('toast-thumb').innerHTML = _thumbHtml(u, item);
  document.getElementById('toast-label').textContent = added ? '❤️ 已收藏' : '🩶 已取消收藏';
  document.getElementById('toast-msg').textContent = item.f;

  var undoEl = document.getElementById('toast-undo');
  undoEl.style.display = 'none';

  pillEl.style.transition = 'opacity 0.18s ease-in';
  toast.classList.add('toast-in');
  requestAnimationFrame(function() {
    requestAnimationFrame(function() {
      pillEl.style.opacity = '1';
    });
  });

  var bar = document.getElementById('toast-bar');
  bar.style.transition = 'none'; bar.style.transform = 'scaleX(1)';
  requestAnimationFrame(function() {
    requestAnimationFrame(function() {
      bar.style.transition = 'transform 3s linear';
      bar.style.transform = 'scaleX(0)';
    });
  });

  _toastTimer = setTimeout(function() {
    _toastTimer = null; _toastCommit = null;
    _hideToast();
  }, 3000);
}

function setFavLayout(mode) {
  _favLayout = (mode === 'grouped') ? 'grouped' : 'flat';
  try { localStorage.setItem(_FAV_LAYOUT_KEY, _favLayout); } catch (e) {}
  document.querySelectorAll('#fav-layout .lt').forEach(function (b) {
    b.classList.toggle('active', b.dataset.fl === _favLayout);
  });
  if (_favView) _renderDetailGrid();
}

function _renderFavGrouped(files) {
  var groupsEl = document.getElementById('fav-groups');
  if (!groupsEl) return;
  groupsEl.innerHTML = '';
  var order = [];
  var map = {};
  files.forEach(function (it) {
    var uid = (it._u && it._u.uid) || '';
    if (!map[uid]) {
      map[uid] = { u: it._u || { uid: uid, display: '(未知用户)' }, items: [] };
      order.push(uid);
    }
    map[uid].items.push(it);
  });
  order.sort(function (a, b) {
    var da = map[a].u.display || map[a].u.screen || a;
    var db = map[b].u.display || map[b].u.screen || b;
    return String(da).localeCompare(String(db), 'zh');
  });
  lbFiles = [];
  order.forEach(function (uid) {
    var g = map[uid];
    var u = g.u;
    var head = document.createElement('div');
    head.className = 'fav-group-head';
    var nm = document.createElement('span');
    nm.className = 'fav-group-name';
    nm.textContent = u.display || u.screen || '(未知用户)';
    head.appendChild(nm);
    if (u.screen) {
      var hd = document.createElement('span');
      hd.className = 'fav-group-handle';
      hd.innerHTML = '<a href="https://x.com/' + encodeURIComponent(u.screen) +
        '" target="_blank" rel="noopener">@' + _hesc(u.screen) + '</a>';
      head.appendChild(hd);
    }
    var cnt = document.createElement('span');
    cnt.className = 'fav-group-count';
    cnt.textContent = g.items.length + ' 项';
    head.appendChild(cnt);
    groupsEl.appendChild(head);
    var grid = document.createElement('div');
    grid.className = 'media-grid';
    g.items.forEach(function (it) {
      var gi = lbFiles.length;
      lbFiles.push(it);
      grid.appendChild(_mgCreateItem(u, it, gi));
    });
    groupsEl.appendChild(grid);
  });
}

/* ── Page loading overlay ── */
function _showPageLoading(text) {
  var el = document.getElementById('page-loading');
  var txt = document.getElementById('pl-text');
  if (txt && text) txt.textContent = text;
  if (el) { el.classList.remove('fade-out'); el.style.display = 'flex'; }
}
function _hidePageLoading() {
  var el = document.getElementById('page-loading');
  if (!el) return;
  el.classList.add('fade-out');
  setTimeout(function() { el.style.display = 'none'; }, 380);
}

/* ── Skeleton screens ── */
function _renderSkeletonCards(count) {
  var host = document.getElementById('vs-host');
  if (!host) return;
  host.innerHTML = '';
  var grid = document.createElement('div');
  grid.className = 'cards-grid';
  for (var i = 0; i < count; i++) {
    var card = document.createElement('div');
    card.className = 'skeleton-card';
    card.innerHTML = '<div class="sk-thumbs"></div><div class="sk-info"><div style="flex:1"><div class="sk-name"></div><div class="sk-handle"></div></div><div class="sk-badge"></div></div>';
    grid.appendChild(card);
  }
  host.appendChild(grid);
}

function _renderSkeletonMedia(count) {
  var grid = document.getElementById('media-grid');
  if (!grid) return;
  grid.innerHTML = '';
  grid.style.paddingTop = ''; grid.style.paddingBottom = '';
  for (var i = 0; i < count; i++) {
    var item = document.createElement('div');
    item.className = 'skeleton-media';
    grid.appendChild(item);
  }
}

/* ── Context menu ── */
function _showCtxMenu(e, items) {
  e.preventDefault();
  e.stopPropagation();
  var menu = document.getElementById('ctx-menu');
  menu.innerHTML = '';
  items.forEach(function(item) {
    var li = document.createElement('li');
    if (item.danger) li.className = 'danger';
    li.textContent = item.label;
    li.onclick = function(ev) { ev.stopPropagation(); _hideCtxMenu(); item.action(); };
    menu.appendChild(li);
  });
  menu.style.display = 'block';
  var x = e.clientX, y = e.clientY;
  var mw = menu.offsetWidth, mh = menu.offsetHeight;
  if (x + mw > window.innerWidth) x = window.innerWidth - mw - 4;
  if (y + mh > window.innerHeight) y = window.innerHeight - mh - 4;
  menu.style.left = x + 'px';
  menu.style.top = y + 'px';
}
function _hideCtxMenu() {
  document.getElementById('ctx-menu').style.display = 'none';
}
document.addEventListener('click', _hideCtxMenu);
document.addEventListener('contextmenu', function(e) {
  if (!e.target.closest('#ctx-menu')) _hideCtxMenu();
});
document.addEventListener('keydown', function(e) {
  if (e.key === 'Escape') _hideCtxMenu();
});

/* ── Toast (Dynamic Island) ── */
var _toastTimer = null;
var _toastCommit = null;

function _confirmDelete(onConfirm) {
  if (_toastTimer) {
    clearTimeout(_toastTimer); _toastTimer = null;
    if (_toastCommit) { _toastCommit(); _toastCommit = null; }
  }
  var toast = document.getElementById('toast');
  var box = document.getElementById('toast-box');
  var cardEl = document.getElementById('toast-card');
  var pillEl = document.getElementById('toast-pill');
  toast.classList.remove('toast-in');
  box.style.display = 'block'; box.style.transition = 'none';
  box.style.height = ''; box.style.borderRadius = '20px';
  cardEl.style.display = 'flex'; cardEl.style.opacity = '1'; cardEl.style.pointerEvents = '';
  pillEl.style.display = 'none'; pillEl.style.opacity = '1';
  toast.style.transition = ''; toast.style.transform = ''; toast.style.opacity = '';
  void toast.offsetWidth;
  document.getElementById('toast-delete-btn').onclick = function() { onConfirm(); };
  document.getElementById('toast-cancel-btn').onclick = function() { _hideToast(); };
  toast.classList.add('toast-in');
}

function _toUndo(thumbHtml, label, msg, onUndo, onCommit) {
  document.getElementById('toast-thumb').innerHTML = thumbHtml;
  document.getElementById('toast-label').textContent = label;
  document.getElementById('toast-msg').textContent = msg;
  document.getElementById('toast-undo').onclick = function() {
    clearTimeout(_toastTimer); _toastTimer = null; _toastCommit = null;
    _hideToast(); onUndo();
  };
  var box = document.getElementById('toast-box');
  var cardEl = document.getElementById('toast-card');
  var pillEl = document.getElementById('toast-pill');
  var startH = box.offsetHeight;
  box.style.display = 'block';
  box.style.height = startH + 'px';
  cardEl.style.transition = 'opacity 0.12s ease-out';
  cardEl.style.opacity = '0';
  cardEl.style.pointerEvents = 'none';
  setTimeout(function() {
    pillEl.style.visibility = 'hidden'; pillEl.style.display = 'flex';
    var targetH = pillEl.offsetHeight;
    pillEl.style.display = 'none'; pillEl.style.visibility = '';
    cardEl.style.display = 'none';
    pillEl.style.display = 'flex'; pillEl.style.opacity = '0';
    box.style.display = 'flex';
    box.style.transition = 'height 0.38s cubic-bezier(0.34,1.56,0.64,1), border-radius 0.3s ease';
    box.style.height = targetH + 'px';
    box.style.borderRadius = '28px';
    setTimeout(function() {
      pillEl.style.transition = 'opacity 0.18s ease-in';
      pillEl.style.opacity = '1';
    }, 180);
    var bar = document.getElementById('toast-bar');
    bar.style.transition = 'none'; bar.style.transform = 'scaleX(1)';
    requestAnimationFrame(function() {
      requestAnimationFrame(function() {
        bar.style.transition = 'transform 5s linear';
        bar.style.transform = 'scaleX(0)';
      });
    });
    _toastCommit = onCommit;
    _toastTimer = setTimeout(function() {
      _toastTimer = null; _toastCommit = null;
      _hideToast(); onCommit();
    }, 5000);
  }, 120);
}

function _hideToast() {
  if (_toastTimer) {
    clearTimeout(_toastTimer); _toastTimer = null;
    if (_toastCommit) { _toastCommit(); _toastCommit = null; }
  }
  var toast = document.getElementById('toast');
  toast.style.transition = 'transform 0.3s ease-in, opacity 0.25s ease-in';
  toast.style.transform = 'translateX(-50%) translateY(-80px) scale(0.85)';
  toast.style.opacity = '0';
  setTimeout(function() {
    toast.classList.remove('toast-in');
    toast.style.transition = ''; toast.style.transform = ''; toast.style.opacity = '';
  }, 300);
}

function _cardThumbsHtml(u) {
  return (u.files || u.preview || []).slice(0, 4).map(function(f) {
    if (_THUMB_BASE && f.ht) return '<img src="' + _tpath(u, f.f) + '" loading="lazy">';
    if (f.t === 'video') return '<video src="' + _mpath(u, f.f) + '" muted playsinline preload="metadata"></video>';
    return '<img src="' + _mpath(u, f.f) + '" loading="lazy">';
  }).join('');
}

function _thumbHtml(u, item) {
  if (!item) return '';
  var src = (_THUMB_BASE && item.ht) ? _tpath(u, item.f) : _mpath(u, item.f);
  if (item.t === 'image') return '<img src="' + src + '" loading="lazy">';
  if (_THUMB_BASE && item.ht) return '<img src="' + src + '" loading="lazy">';
  return '<video src="' + src + '" muted playsinline preload="metadata"></video>';
}

function _updateTopbarMeta() {
  document.getElementById('topbar-meta').textContent =
    _visibleUsers.length + ' 位用户 · ' +
    _visibleUsers.reduce(function(s,u){return s+_countFiles(u);},0) + ' 张媒体';
}

function _deleteUser(u) {
  var count = _countFiles(u);
  var thumbEl = document.getElementById('toast-card-thumb');
  var n = Math.min(count, 4);
  thumbEl.className = n === 1 ? 'single' : n === 3 ? 'three' : '';
  thumbEl.innerHTML = _cardThumbsHtml(u);
  document.getElementById('toast-card-body').innerHTML =
    '删除 <b style="color:#f2f2f7">@' + _hesc(u.screen || u.uid) + '</b> 及其全部 ' + count + ' 个媒体？';
  _confirmDelete(function() {
    var gi = USERS.indexOf(u), vi = _visibleUsers.indexOf(u);
    if (gi >= 0) USERS.splice(gi, 1);
    if (vi >= 0) _visibleUsers.splice(vi, 1);
    _vsCache = {}; _vs.start = -1; _vs.end = -1;
    _vsRefresh(); _updateTopbarMeta();
    _toUndo(
      _thumbHtml(u, (u.files || u.preview || [])[0]),
      '已删除用户',
      '@' + (u.screen || u.uid),
      function() {
        if (gi >= 0) USERS.splice(gi, 0, u);
        if (vi >= 0) _visibleUsers.splice(vi, 0, u);
        _vsCache = {}; _vs.start = -1; _vs.end = -1;
        _vsRefresh(); _updateTopbarMeta();
      },
      function() {
        fetch('/api/user/' + encodeURIComponent(u.uid), {method:'DELETE'})
          .catch(function() { alert('删除失败，请刷新页面'); });
      }
    );
  });
}

function _deleteMedia(u, item) {
  var thumbEl = document.getElementById('toast-card-thumb');
  thumbEl.className = 'single';
  thumbEl.innerHTML = _thumbHtml(u, item);
  document.getElementById('toast-card-body').textContent =
    '删除此' + (item.t === 'video' ? '视频' : '图片') + '？';
  _confirmDelete(function() {
    var i = u.files.indexOf(item);
    if (i >= 0) u.files.splice(i, 1);
    _renderDetailGrid();
    _toUndo(
      _thumbHtml(u, item),
      '已删除媒体',
      item.f,
      function() {
        if (i >= 0) u.files.splice(i, 0, item); else u.files.push(item);
        _renderDetailGrid();
      },
      function() {
        fetch('/api/media/' + encodeURIComponent(u.uid) + '/' + encodeURIComponent(item.f), {method:'DELETE'})
          .catch(function() { alert('删除失败，请刷新页面'); });
      }
    );
  });
}

function _exitSelMode() {
  if (!_selMode) return;
  _selMode = false;
  _selSet.clear();
  var btn = document.getElementById('sel-toggle');
  if (btn) { btn.textContent = '多选'; btn.classList.remove('active'); }
  document.getElementById('sel-bar').classList.remove('active');
  var grid = document.getElementById('media-grid');
  if (grid) {
    grid.classList.remove('sel-mode');
    _mgVS.cache.forEach(function(div) {
      div.classList.remove('sel-active');
      var ck = div.querySelector('.sel-check');
      if (ck) ck.textContent = '';
    });
  }
}

function toggleSelMode() {
  _selMode = !_selMode;
  _selSet.clear();
  var btn = document.getElementById('sel-toggle');
  btn.textContent = _selMode ? '取消' : '多选';
  btn.classList.toggle('active', _selMode);
  var grid = document.getElementById('media-grid');
  if (grid) {
    grid.classList.toggle('sel-mode', _selMode);
    _mgVS.cache.forEach(function(div) {
      div.classList.remove('sel-active');
      var ck = div.querySelector('.sel-check');
      if (ck) ck.textContent = '';
    });
  }
  _updateSelBar();
}

function _updateSelBar() {
  var n = _selSet.size;
  document.getElementById('sel-count').textContent = '已选 ' + n + ' 项';
  document.getElementById('sel-del-btn').disabled = n === 0;
  document.getElementById('sel-bar').classList.toggle('active', _selMode);
}

function _deleteSelected() {
  var n = _selSet.size;
  if (n === 0) return;
  var u = currentUser;
  var selItems = (u.files || []).filter(function(item) { return _selSet.has(item.f); });
  var thumbEl = document.getElementById('toast-card-thumb');
  var cnt = Math.min(n, 4);
  thumbEl.className = cnt === 1 ? 'single' : cnt === 3 ? 'three' : '';
  thumbEl.innerHTML = selItems.slice(0, 4).map(function(item) { return _thumbHtml(u, item); }).join('');
  document.getElementById('toast-card-body').innerHTML =
    '删除已选 <b style="color:#f2f2f7">' + n + '</b> 个媒体？';
  _confirmDelete(function() {
    var origFiles = (u.files || []).slice();
    u.files = (u.files || []).filter(function(item) { return !_selSet.has(item.f); });
    var firstItem = selItems[0];
    _exitSelMode();
    _renderDetailGrid();
    _toUndo(
      firstItem ? _thumbHtml(u, firstItem) : '',
      '已删除 ' + selItems.length + ' 个媒体',
      u.screen || u.uid,
      function() { u.files = origFiles; _renderDetailGrid(); },
      function() {
        selItems.forEach(function(item) {
          fetch('/api/media/' + encodeURIComponent(u.uid) + '/' + encodeURIComponent(item.f), {method:'DELETE'})
            .catch(function() {});
        });
      }
    );
  });
}

var _visibleUsers = USERS.slice();
var _userSort = 'name';
var _mediaFilter = 'all';
var _sortOrder = 'default';
var _selMode = false;
var _selSet = new Set();
var _userSelMode = false;
var _userSelSet = new Set();

/* ── Paginated user-list state (API mode only) ── */
var _USER_PAGE = 30;
var _MAX_USER_CACHE = 120;
var _userPage = {
  q: '', sort: 'name', total: -1, loading: false, done: false,
  reqId: 0, scrollSentinel: 1500,
};
function _searchInputValue() {
  var el = document.getElementById('search-input');
  return (el && el.value) ? el.value.trim() : '';
}

function _buildVisibleUsers(q) {
  var base = q ? USERS.filter(function(u) {
    var s = (u.display + ' ' + u.screen + ' ' + u.uid).toLowerCase();
    return s.indexOf(q.toLowerCase()) >= 0;
  }) : USERS.slice();
  if (_userSort === 'count') {
    base.sort(function(a, b) { return b.count - a.count; });
  } else if (_userSort === 'recent') {
    base.sort(function(a, b) { return (b.latest || '').localeCompare(a.latest || ''); });
  }
  return base;
}

function _resetUserPage() {
  _userPage.total = -1; _userPage.loading = false; _userPage.done = false;
  _userPage.reqId++; USERS = []; _visibleUsers = [];
  _vsCache = {}; _vs.start = -1; _vs.end = -1;
}

function _loadMoreUsers() {
  if (!_API_MODE) return Promise.resolve();
  if (_userPage.loading || _userPage.done) return Promise.resolve();
  _userPage.loading = true;
  var reqId = ++_userPage.reqId;
  var offset = USERS.length;
  var params = new URLSearchParams({
    offset: String(offset), limit: String(_USER_PAGE), sort: _userPage.sort,
  });
  if (_userPage.q) params.set('q', _userPage.q);
  return fetch('/api/users?' + params.toString())
    .then(function(r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
    .then(function(data) {
      if (reqId !== _userPage.reqId) return;
      var batch = (data && data.users) || [];
      _userPage.total = (data && typeof data.total === 'number') ? data.total : (USERS.length + batch.length);
      USERS = USERS.concat(batch);
      _visibleUsers = USERS;
      if (batch.length < _USER_PAGE || USERS.length >= _userPage.total) _userPage.done = true;
      _userPage.loading = false;
      _vsRefresh();
      _updatePagedTopbarMeta();
      if (_vsSentinel && _userPage.done) _vsSentinel.style.display = 'none';
    })
    .catch(function() { _userPage.loading = false; });
}

function _updatePagedTopbarMeta() {
  var el = document.getElementById('topbar-meta');
  if (!el) return;
  if (_API_MODE) {
    var loaded = USERS.length;
    var total = _userPage.total < 0 ? loaded : _userPage.total;
    el.textContent = total + ' 位用户' + (loaded < total ? '（已加载 ' + loaded + '）' : '');
  } else {
    _updateTopbarMeta();
  }
}

function setUserSort(s) {
  _userSort = s;
  document.querySelectorAll('#ust-wrap .st').forEach(function(b) {
    b.classList.toggle('active', b.id === 'ust-' + s);
  });
  if (_API_MODE) {
    _userPage.sort = s; _resetUserPage();
    _vsRefresh(); _updatePagedTopbarMeta(); _loadMoreUsers();
  } else {
    onSearch(_searchInputValue());
  }
}

function setSort(s) {
  _sortOrder = s;
  document.querySelectorAll('[data-s]').forEach(function(b) { b.classList.toggle('active', b.dataset.s === s); });
  if (_API_MODE && currentUser && !_favView) {
    currentUser.files = []; currentUser.filesLoaded = false;
    _resetMediaPage(currentUser.uid);
    _mgVS.items = []; _mgVS.start = -1; _mgVS.end = -1; _mgVS.cache = new Map();
    var grid = document.getElementById('media-grid');
    if (grid) { grid.innerHTML = ''; grid.style.paddingTop = ''; grid.style.paddingBottom = ''; }
    _loadMoreMedia().then(function() { _renderDetailGrid(); });
    return;
  }
  _renderDetailGrid();
}

function _applySortFilter(files) {
  var out = _mediaFilter === 'all' ? files.slice() : files.filter(function(item) { return item.t === _mediaFilter; });
  if (_sortOrder !== 'default') {
    out.sort(function(a, b) {
      var ta = a.ts || 0, tb = b.ts || 0;
      return _sortOrder === 'desc' ? tb - ta : ta - tb;
    });
  }
  return out;
}

/* ── Paginated media-grid state (API mode only) ── */
var _MEDIA_PAGE = 100;
var _mediaPage = {
  uid: '', total: -1, loadedCount: 0, loading: false, done: false,
  reqId: 0, scrollSentinel: 1200,
};

function _resetMediaPage(uid) {
  _mediaPage.uid = uid; _mediaPage.total = -1; _mediaPage.loadedCount = 0;
  _mediaPage.loading = false; _mediaPage.done = false; _mediaPage.reqId++;
}

function _loadMoreMedia() {
  if (!_API_MODE) return Promise.resolve();
  if (_mediaPage.loading || _mediaPage.done) return Promise.resolve();
  var u = currentUser;
  if (!u || u.uid !== _mediaPage.uid) return Promise.resolve();
  _mediaPage.loading = true;
  var reqId = ++_mediaPage.reqId;
  var offset = _mediaPage.loadedCount;
  var params = new URLSearchParams({
    offset: String(offset), limit: String(_MEDIA_PAGE), order: _sortOrder,
  });
  if (_mediaFilter && _mediaFilter !== 'all') params.set('type', _mediaFilter);
  return fetch('/api/media/' + encodeURIComponent(u.uid) + '?' + params.toString())
    .then(function(r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
    .then(function(data) {
      if (reqId !== _mediaPage.reqId) return;
      if (!u || u.uid !== _mediaPage.uid) return;
      var items = (data && data.items) || [];
      _mediaPage.total = (data && typeof data.total === 'number') ? data.total : (_mediaPage.loadedCount + items.length);
      u.files = (u.files || []).concat(items);
      u.filesLoaded = true;
      _mediaPage.loadedCount = u.files.length;
      if (items.length < _MEDIA_PAGE || _mediaPage.loadedCount >= _mediaPage.total) _mediaPage.done = true;
      _mediaPage.loading = false;
      lbFiles = u.files;
      _mgVS.items = u.files;
      _mgVS.rows = Math.ceil(_mgVS.items.length / Math.max(1, _mgVS.cols));
      _mgScroll();
      if (_mgSentinel && _mediaPage.done) _mgSentinel.style.display = 'none';
      var label = _mediaPage.total + ' 张媒体';
      if (_mediaPage.loadedCount < _mediaPage.total) label += '（已加载 ' + _mediaPage.loadedCount + '）';
      var mt = document.getElementById('topbar-meta');
      if (mt) mt.textContent = label;
    })
    .catch(function() { _mediaPage.loading = false; });
}

function _exitUserSelMode() {
  if (!_userSelMode) return;
  _userSelMode = false; _userSelSet.clear();
  Object.keys(_vsCache).forEach(function(k) {
    var c = _vsCache[k];
    c.classList.remove('card-selected');
    var ck = c.querySelector('.card-sel-check');
    if (ck) ck.textContent = '';
  });
  var btn = document.getElementById('user-sel-toggle');
  if (btn) { btn.textContent = '多选'; btn.classList.remove('active'); }
  document.getElementById('sel-bar').classList.remove('active');
  document.getElementById('view-cards').classList.remove('user-sel-mode');
}

function toggleUserSelMode() {
  _userSelMode = !_userSelMode; _userSelSet.clear();
  Object.keys(_vsCache).forEach(function(k) {
    var c = _vsCache[k];
    c.classList.remove('card-selected');
    var ck = c.querySelector('.card-sel-check');
    if (ck) ck.textContent = '';
  });
  var btn = document.getElementById('user-sel-toggle');
  btn.textContent = _userSelMode ? '取消' : '多选';
  btn.classList.toggle('active', _userSelMode);
  document.getElementById('view-cards').classList.toggle('user-sel-mode', _userSelMode);
  _updateUserSelBar();
}

function _updateUserSelBar() {
  var n = _userSelSet.size;
  document.getElementById('sel-count').textContent = '已选 ' + n + ' 位用户';
  document.getElementById('sel-del-btn').disabled = n === 0;
  document.getElementById('sel-bar').classList.toggle('active', _userSelMode);
}

function _deleteSelectedUsers() {
  var n = _userSelSet.size;
  if (n === 0) return;
  var selUsers = _visibleUsers.filter(function(u) { return _userSelSet.has(u.uid); });
  var thumbEl = document.getElementById('toast-card-thumb');
  var cnt = Math.min(n, 4);
  thumbEl.className = cnt === 1 ? 'single' : cnt === 3 ? 'three' : '';
  thumbEl.innerHTML = selUsers.slice(0, 4).map(function(u) {
    var f = u.files && u.files[0];
    return f ? _thumbHtml(u, f) : '<div style="background:#2c2c2e;width:100%;height:100%"></div>';
  }).join('');
  document.getElementById('toast-card-body').innerHTML =
    '删除已选 <b style="color:#f2f2f7">' + n + '</b> 位用户（含全部媒体）？';
  _confirmDelete(function() {
    selUsers.forEach(function(u) {
      var gi = USERS.indexOf(u);
      if (gi >= 0) USERS.splice(gi, 1);
    });
    _exitUserSelMode();
    _vsCache = {};
    _visibleUsers = _buildVisibleUsers(document.getElementById('search-input').value || '');
    _vs.start = -1; _vs.end = -1; _vsRefresh();
    var firstUser = selUsers[0];
    var firstThumb = firstUser && firstUser.files && firstUser.files[0] ? _thumbHtml(firstUser, firstUser.files[0]) : '';
    _toUndo(
      firstThumb,
      '已删除 ' + selUsers.length + ' 位用户',
      selUsers.map(function(u) { return u.screen || u.uid; }).join(', '),
      function() {
        selUsers.forEach(function(u) { USERS.push(u); });
        _vsCache = {};
        _visibleUsers = _buildVisibleUsers(document.getElementById('search-input').value || '');
        _vs.start = -1; _vs.end = -1; _vsRefresh();
      },
      function() {
        selUsers.forEach(function(u) {
          fetch('/api/user/' + encodeURIComponent(u.uid), {method:'DELETE'}).catch(function() {});
        });
      }
    );
  });
}

function deleteSelectedDispatch() {
  if (_userSelMode) _deleteSelectedUsers();
  else _deleteSelected();
}

function _configFilterTabs(files) {
  var total = files.length;
  var imgCount = files.filter(function(f){return f.t==='image';}).length;
  var vidCount = files.filter(function(f){return f.t==='video';}).length;
  document.querySelector('[data-f="all"]').textContent = '全部 ' + total;
  document.querySelector('[data-f="image"]').textContent = '图片 ' + imgCount;
  document.querySelector('[data-f="video"]').textContent = '视频 ' + vidCount;
  document.querySelector('[data-f="image"]').style.display = imgCount ? '' : 'none';
  document.querySelector('[data-f="video"]').style.display = vidCount ? '' : 'none';
  var hasDates = files.some(function(f) { return f.ts; });
  document.querySelectorAll('.st,.sort-divider').forEach(function(el) {
    el.style.display = hasDates ? '' : 'none';
  });
  var flWrap = document.getElementById('fav-layout');
  var flDiv = document.getElementById('fav-layout-div');
  if (flWrap) flWrap.style.display = _favView ? 'inline-flex' : 'none';
  if (flDiv) flDiv.style.display = _favView ? '' : 'none';
  if (_favView) {
    document.querySelectorAll('#fav-layout .lt').forEach(function (b) {
      b.classList.toggle('active', b.dataset.fl === _favLayout);
    });
  }
  document.getElementById('filter-tabs').style.display = '';
}

function showFavorites(noHistory) {
  _exitSelMode(); _exitUserSelMode();
  if (!_favView) _cardListScrollY = window.scrollY;
  _favView = true; currentUser = null;
  _favItems = _buildFavItems();
  if (!noHistory) history.pushState({view:'fav'}, '', '#favorites');
  if (window._mediaObs) { window._mediaObs.disconnect(); window._mediaObs = null; }
  document.getElementById('view-cards').style.display = 'none';
  window.scrollTo(0, 0);
  document.getElementById('view-detail').style.display = 'block';
  document.getElementById('back-btn').style.display = 'flex';
  document.getElementById('search-input').style.display = 'none';
  document.getElementById('ust-wrap').style.display = 'none';
  document.getElementById('topbar-title').textContent = '❤️ 收藏夹';
  document.getElementById('detail-name').textContent = '收藏夹';
  document.getElementById('detail-meta').innerHTML = '共 ' + _favItems.length + ' 项收藏';
  _mediaFilter = 'all'; _sortOrder = 'default';
  document.querySelectorAll('.ft').forEach(function(b) { b.classList.toggle('active', b.dataset.f === 'all'); });
  document.querySelectorAll('.st').forEach(function(b) { b.classList.toggle('active', b.dataset.s === 'default'); });
  var stog = document.getElementById('sel-toggle');
  if (stog) stog.style.display = 'none';
  if (_favItems.length === 0) {
    document.getElementById('filter-tabs').style.display = 'none';
    document.getElementById('topbar-meta').textContent = '0 张媒体';
    var fg0 = document.getElementById('fav-groups');
    if (fg0) { fg0.style.display = 'none'; fg0.innerHTML = ''; }
    var grid = document.getElementById('media-grid');
    grid.style.display = ''; grid.style.paddingTop = ''; grid.style.paddingBottom = '';
    grid.innerHTML =
      '<div style="grid-column:1/-1;padding:80px 20px;text-align:center;color:#71767b;font-size:15px">' +
      '还没有收藏任何媒体<br><span style="font-size:13px">把鼠标移到图片上，点左上角的 ♥ 即可收藏</span></div>';
    _mgVS.items = []; _mgVS.rows = 0; _mgVS.start = -1; _mgVS.end = -1;
    return;
  }
  _configFilterTabs(_favItems);
  _renderDetailGrid();
}

function _showUserByUid(uid, noHistory) {
  var u = { uid: uid, display: uid, screen: '', count: 0, latest: '', preview: [], files: [] };
  USERS.push(u); _visibleUsers = USERS;
  var idx = USERS.length - 1;
  if (!noHistory) history.pushState({view:'user',uid:uid}, '', '#user-' + encodeURIComponent(uid));
  else history.replaceState({view:'user',uid:uid}, '', '#user-' + encodeURIComponent(uid));
  showUser(idx, true);
}

function showUser(idx, noHistory) {
  _exitSelMode(); _exitUserSelMode(); _favView = false;
  var _fg = document.getElementById('fav-groups');
  if (_fg) { _fg.style.display = 'none'; _fg.innerHTML = ''; }
  var _mg0 = document.getElementById('media-grid');
  if (_mg0) _mg0.style.display = '';
  _cardListScrollY = window.scrollY;
  currentUser = _visibleUsers[idx];
  var u = currentUser;
  if (!noHistory) history.pushState({view:'user',uid:u.uid}, '', '#user-' + encodeURIComponent(u.uid));
  document.getElementById('view-cards').style.display = 'none';
  window.scrollTo(0, 0);
  document.getElementById('view-detail').style.display = 'block';
  document.getElementById('back-btn').style.display = 'flex';
  document.getElementById('search-input').style.display = 'none';
  document.getElementById('ust-wrap').style.display = 'none';
  document.getElementById('topbar-title').textContent = u.display + (u.screen ? ' @' + u.screen : '');
  document.getElementById('detail-name').textContent = u.display;
  if (window._mediaObs) { window._mediaObs.disconnect(); window._mediaObs = null; }
  _mediaFilter = 'all'; _sortOrder = 'default';
  document.querySelectorAll('.ft').forEach(function(b) { b.classList.toggle('active', b.dataset.f === 'all'); });
  document.querySelectorAll('.st').forEach(function(b) { b.classList.toggle('active', b.dataset.s === 'default'); });

  function _renderWithFiles() {
    var total = u.files.length;
    document.getElementById('topbar-meta').textContent = total + ' 张媒体';
    document.getElementById('detail-meta').innerHTML =
      (u.screen ? '<a class="handle-link" href="https://x.com/' + encodeURIComponent(u.screen) + '" target="_blank" rel="noopener">@' + _hesc(u.screen) + '</a>' : '')
      + (u.uid ? ' · ID：' + _hesc(u.uid) : '') + ' · ' + total + ' 张';
    var stog = document.getElementById('sel-toggle');
    if (stog) stog.style.display = '';
    _configFilterTabs(u.files);
    _renderDetailGrid();
  }

  if (_API_MODE && !u.filesLoaded) {
    var cnt = u.count || '…';
    document.getElementById('topbar-meta').textContent = cnt + ' 张媒体';
    document.getElementById('detail-meta').innerHTML =
      (u.screen ? '<a class="handle-link" href="https://x.com/' + encodeURIComponent(u.screen) + '" target="_blank" rel="noopener">@' + _hesc(u.screen) + '</a>' : '')
      + (u.uid ? ' · ID：' + _hesc(u.uid) : '') + ' · ' + cnt + ' 张';
    document.getElementById('filter-tabs').style.display = 'none';
    _renderSkeletonMedia(20);
    if (!u._fetching) {
      u._fetching = true;
      _showPageLoading('@' + (u.screen || u.uid) + ' 的媒体加载中…');
      u.files = [];
      _resetMediaPage(u.uid);

      fetch('/api/media-meta/' + encodeURIComponent(u.uid))
        .then(function(r) { return r.ok ? r.json() : null; })
        .catch(function() { return null; })
        .then(function(meta) {
          if (currentUser !== u || !meta) return;
          var fakeFiles = [];
          var hasDates = !!meta.has_dates;
          for (var i = 0; i < (meta.image || 0); i++) fakeFiles.push({t:'image', ts: hasDates ? 1 : 0});
          for (var j = 0; j < (meta.video || 0); j++) fakeFiles.push({t:'video', ts: hasDates ? 1 : 0});
          _configFilterTabs(fakeFiles);
          var total = meta.total || 0;
          document.getElementById('topbar-meta').textContent = total + ' 张媒体';
          document.getElementById('detail-meta').innerHTML =
            (u.screen ? '<a class="handle-link" href="https://x.com/' + encodeURIComponent(u.screen) + '" target="_blank" rel="noopener">@' + _hesc(u.screen) + '</a>' : '')
            + (u.uid ? ' · ID：' + _hesc(u.uid) : '') + ' · ' + total + ' 张';
        });

      _loadMoreMedia().then(function() {
        u._fetching = false; _hidePageLoading();
        if (currentUser !== u) return;
        var stog = document.getElementById('sel-toggle');
        if (stog) stog.style.display = '';
        if (u.files.length === 0) _configFilterTabs([]);
        _renderDetailGrid();
      }).catch(function() {
        u._fetching = false; _hidePageLoading();
        if (currentUser === u) {
          document.getElementById('media-grid').innerHTML =
            '<div style="padding:60px;text-align:center;color:#f4212e;font-size:15px">' +
            '加载失败，<a href="javascript:void(0)" onclick="showUser(' + idx + ',true)" style="color:#0a84ff">重试</a></div>';
        }
      });
    }
  } else {
    _renderWithFiles();
  }
}

function showCards(noHistory) {
  _exitSelMode(); _favView = false;
  var _fg = document.getElementById('fav-groups');
  if (_fg) { _fg.style.display = 'none'; _fg.innerHTML = ''; }
  var _mg0 = document.getElementById('media-grid');
  if (_mg0) { _mg0.style.display = ''; _mg0.innerHTML = ''; _mg0.style.paddingTop = ''; _mg0.style.paddingBottom = ''; }
  _mgVS.cache = new Map(); _mgVS.items = []; _mgVS.rows = 0; _mgVS.start = -1; _mgVS.end = -1;
  document.getElementById('view-detail').style.display = 'none';
  document.getElementById('view-cards').style.display = 'block';
  document.getElementById('back-btn').style.display = 'none';
  document.getElementById('search-input').style.display = '';
  document.getElementById('ust-wrap').style.display = 'flex';
  document.getElementById('topbar-title').textContent = 'X Gallery';
  if (_API_MODE) {
    _updatePagedTopbarMeta();
  } else {
    onSearch(document.getElementById('search-input').value || '');
  }
  _vsEvictCache(_vs.start, _vs.end);
  requestAnimationFrame(function() {
    window.scrollTo(0, _cardListScrollY);
    _vsSyncSentinel();
    _vsUpdate();
  });
}

/* ═══════════════════════════════════════════════════════════════════════════
   Lightbox — with gesture support, preloading, double-tap zoom
   ═══════════════════════════════════════════════════════════════════════════ */

var _lbScale = 1;
var _lbDrag = {on:false, moved:false, sx:0, sy:0, tx:0, ty:0};
var _lbPreloadCache = {};
var _lbLastTap = 0;

function _lbPreload(idx) {
  [-2, -1, 1, 2].forEach(function(offset) {
    var pi = idx + offset;
    if (pi < 0 || pi >= lbFiles.length) return;
    var key = pi + ':' + (lbFiles[pi]._u || currentUser || {}).uid;
    if (_lbPreloadCache[key]) return;
    var item = lbFiles[pi];
    if (item.t === 'image') {
      var img = new Image();
      img.src = _mpath(item._u || currentUser, item.f);
      _lbPreloadCache[key] = img;
    }
  });
}

function lbOpen(idx) {
  _lbResetZoom();
  lbIdx = idx;
  lbRender();
  document.getElementById('lightbox').classList.add('active');
  document.body.style.overflow = 'hidden';
  _lbPreload(idx);
}

function lbClose() {
  _lbResetZoom();
  document.getElementById('lightbox').classList.remove('active');
  document.body.style.overflow = '';
  var vid = document.getElementById('lb-media');
  if (vid.tagName === 'VIDEO') { vid.pause(); vid.src = ''; }
  else if (vid.tagName === 'IMG') { vid.src = ''; }
  _lbPreloadCache = {};
}

function lbNav(dir) {
  lbIdx = (lbIdx + dir + lbFiles.length) % lbFiles.length;
  lbRender();
  _lbPreload(lbIdx);
}

function lbRender() {
  _lbResetZoom();
  var item = lbFiles[lbIdx];
  var ou = item._u || currentUser;
  var path = _mpath(ou, item.f);
  var el = document.getElementById('lb-media');

  if (item.t === 'video') {
    if (el.tagName !== 'VIDEO') {
      var v = document.createElement('video');
      v.id = 'lb-media'; v.setAttribute('controls', ''); v.setAttribute('autoplay', '');
      v.setAttribute('loop', ''); v.setAttribute('muted', '');
      v.className = 'lb-video';
      el.replaceWith(v); el = v;
    }
    el.src = path; el.load(); el.play().catch(function(){});
  } else {
    if (el.tagName !== 'IMG') {
      var img = document.createElement('img');
      img.id = 'lb-media'; img.alt = item.f;
      el.replaceWith(img); el = img;
    }
    el.src = path; el.alt = item.f;
  }
  _lbAttachZoom(el);
  document.getElementById('lb-counter').textContent = (lbIdx + 1) + ' / ' + lbFiles.length;
  var tlink = document.getElementById('lb-tweet');
  if (tlink) {
    if (item.tid) { tlink.href = 'https://x.com/i/web/status/' + item.tid; tlink.style.display = 'inline-block'; }
    else { tlink.style.display = 'none'; }
  }
  var fav = document.getElementById('lb-fav');
  if (fav) fav.classList.toggle('on', ou ? _isFav(ou.uid, item.f) : false);
}

function lbToggleFav() {
  var item = lbFiles[lbIdx];
  if (!item) return;
  var ou = item._u || currentUser;
  if (!ou) return;
  _toggleFav(ou, item, null);
  var fav = document.getElementById('lb-fav');
  if (fav) fav.classList.toggle('on', _isFav(ou.uid, item.f));
  var cached = _mgVS.cache.get(lbIdx);
  if (cached) {
    var h = cached.querySelector('.fav-heart');
    if (h) h.classList.toggle('on', _isFav(ou.uid, item.f));
  }
}

function _lbApplyTransform(el) {
  el.style.transform = 'translate(' + _lbDrag.tx + 'px,' + _lbDrag.ty + 'px) scale(' + _lbScale + ')';
  el.style.cursor = _lbScale > 1 ? (_lbDrag.on ? 'grabbing' : 'grab') : 'default';
}

function _lbResetZoom() {
  _lbScale = 1;
  _lbDrag = {on:false, moved:false, sx:0, sy:0, tx:0, ty:0};
  var el = document.getElementById('lb-media');
  if (el && el.tagName === 'IMG') {
    el.style.transform = ''; el.style.cursor = 'default';
    el.style.width = ''; el.style.height = '';
    el.style.maxWidth = ''; el.style.maxHeight = '';
  }
}

function _lbAttachZoom(el) {
  if (el.tagName !== 'IMG') {
    el.onclick = function(e) { e.stopPropagation(); };
    return;
  }
  el.onclick = function(e) { e.stopPropagation(); };

  el.onwheel = function(e) {
    e.preventDefault(); e.stopPropagation();
    var factor = (e.deltaY || e.deltaX || 0) < 0 ? 1.12 : 1 / 1.12;
    var newScale = Math.min(10, Math.max(1, _lbScale * factor));
    if (newScale === _lbScale) return;
    if (newScale === 1) {
      _lbScale = 1; _lbDrag.tx = 0; _lbDrag.ty = 0;
      el.style.transition = 'transform .15s ease';
      el.style.width = ''; el.style.height = '';
      el.style.maxWidth = ''; el.style.maxHeight = '';
      _lbApplyTransform(el); return;
    }
    if (_lbScale === 1) {
      var bw = el.clientWidth, bh = el.clientHeight;
      el.style.maxWidth = 'none'; el.style.maxHeight = 'none';
      el.style.width = bw + 'px'; el.style.height = bh + 'px';
    }
    var cx = window.innerWidth / 2, cy = window.innerHeight / 2;
    var ratio = newScale / _lbScale;
    _lbDrag.tx = _lbDrag.tx * ratio + (e.clientX - cx) * (1 - ratio);
    _lbDrag.ty = _lbDrag.ty * ratio + (e.clientY - cy) * (1 - ratio);
    _lbScale = newScale;
    el.style.transition = 'none';
    _lbApplyTransform(el);
  };

  el.onpointerdown = function(e) {
    if (e.button !== 0) return;
    e.preventDefault();
    el.setPointerCapture(e.pointerId);
    _lbDrag.on = true; _lbDrag.moved = false;
    _lbDrag.sx = e.clientX - _lbDrag.tx;
    _lbDrag.sy = e.clientY - _lbDrag.ty;
    el.style.cursor = _lbScale > 1 ? 'grabbing' : 'default';
  };
  el.onpointermove = function(e) {
    if (!_lbDrag.on) return;
    var nx = e.clientX - _lbDrag.sx;
    var ny = e.clientY - _lbDrag.sy;
    if (Math.abs(nx - _lbDrag.tx) > 3 || Math.abs(ny - _lbDrag.ty) > 3) _lbDrag.moved = true;
    _lbDrag.tx = nx; _lbDrag.ty = ny;
    el.style.transition = 'none';
    _lbApplyTransform(el);
  };
  el.onpointerup = function(e) {
    if (!_lbDrag.on) return;
    _lbDrag.on = false;
    _lbApplyTransform(el);
  };

  /* Double-tap / double-click to toggle zoom */
  el.ondblclick = function(e) {
    e.preventDefault(); e.stopPropagation();
    if (_lbScale > 1) {
      _lbScale = 1; _lbDrag.tx = 0; _lbDrag.ty = 0;
      el.style.transition = 'transform .2s ease';
      el.style.width = ''; el.style.height = '';
      el.style.maxWidth = ''; el.style.maxHeight = '';
      _lbApplyTransform(el);
    } else {
      var bw = el.clientWidth, bh = el.clientHeight;
      el.style.transition = 'transform .2s ease';
      el.style.maxWidth = 'none'; el.style.maxHeight = 'none';
      el.style.width = bw + 'px'; el.style.height = bh + 'px';
      _lbScale = 2;
      _lbDrag.tx = 0; _lbDrag.ty = 0;
      _lbApplyTransform(el);
    }
  };

  /* Touch swipe to navigate */
  var _touchStartX = 0, _touchStartY = 0, _touchStartTime = 0;
  el.ontouchstart = function(e) {
    if (_lbScale > 1) return;
    var t = e.touches[0];
    _touchStartX = t.clientX; _touchStartY = t.clientY;
    _touchStartTime = Date.now();
  };
  el.ontouchend = function(e) {
    if (_lbScale > 1) return;
    var t = e.changedTouches[0];
    var dx = t.clientX - _touchStartX;
    var dy = t.clientY - _touchStartY;
    var dt = Date.now() - _touchStartTime;
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5 && dt < 400) {
      e.preventDefault();
      lbNav(dx < 0 ? 1 : -1);
    }
  };
}

document.addEventListener('keydown', function(e) {
  var lb = document.getElementById('lightbox');
  if (lb.classList.contains('active')) {
    if (e.key === 'ArrowLeft') lbNav(-1);
    else if (e.key === 'ArrowRight') lbNav(1);
    else if (e.key === 'Escape') lbClose();
    else if (e.key === 'f' || e.key === 'F') { e.preventDefault(); lbToggleFav(); }
    return;
  }
  /* Global shortcuts */
  if (e.key === '/' && document.activeElement.tagName !== 'INPUT' && document.activeElement.tagName !== 'TEXTAREA') {
    e.preventDefault();
    document.getElementById('search-input').focus();
  }
  if (e.key === 'Escape') {
    if (document.getElementById('search-overlay').style.display === 'flex') {
      closeSearch();
    } else if (document.getElementById('view-detail').style.display !== 'none') {
      showCards();
    }
  }
});

document.getElementById('lightbox').addEventListener('wheel', function(e) {
  if (document.getElementById('lightbox').classList.contains('active')) e.preventDefault();
}, {passive: false});

/* ═══════════════════════════════════════════════════════════════════════════
   Virtual scroll (card list)
   ═══════════════════════════════════════════════════════════════════════════ */
var _vs = {rowH: 246, perRow: 1, start: -1, end: -1, totalRows: 0};
var _vsWrap = null, _vsGrid = null, _vsSentinel = null, _vsSentinelObs = null;
var _vsCache = {};
var _vsRafPending = false;

var _vsThumbObs = new IntersectionObserver(function(entries) {
  entries.forEach(function(entry) {
    if (!entry.isIntersecting || entry.target._vsLoaded) return;
    entry.target._vsLoaded = true;
    _vsThumbObs.unobserve(entry.target);
    var u = entry.target._vsUser;
    var thumbItems = u.filesLoaded ? u.files : (u.preview || u.files || []);
    thumbItems.slice(0, 6).forEach(function(item) {
      var path = _mpath(u, item.f);
      if (item.t === 'video' && item.ht && _THUMB_BASE) {
        var img = document.createElement('img');
        img.src = _tpath(u, item.f); img.alt = item.f;
        img.className = 'thumb-img'; entry.target.appendChild(img);
      } else if (item.t === 'video') {
        var v = document.createElement('video');
        v.setAttribute('muted', ''); v.setAttribute('playsinline', ''); v.setAttribute('preload', 'metadata');
        v.src = path; v.className = 'thumb-video'; entry.target.appendChild(v);
      } else {
        var img = document.createElement('img');
        img.src = path; img.alt = item.f;
        img.className = 'thumb-img'; entry.target.appendChild(img);
      }
    });
  });
}, {rootMargin: '400px'});

function _vsInit() {
  var host = document.getElementById('vs-host');
  _vsWrap = host;
  _vsGrid = document.createElement('div');
  _vsGrid.className = 'cards-grid';
  _vsWrap.appendChild(_vsGrid);
  _vsSentinel = document.createElement('div');
  _vsSentinel.style.cssText = 'width:100%;height:1px;pointer-events:none';
  _vsWrap.appendChild(_vsSentinel);
  window.addEventListener('scroll', _vsOnScroll, {passive:true});
  window.addEventListener('resize', _vsOnResize, {passive:true});
  if (typeof IntersectionObserver !== 'undefined') {
    _vsSentinelObs = new IntersectionObserver(function(entries) {
      if (!_API_MODE) return;
      entries.forEach(function(e) {
        if (e.isIntersecting && !_userPage.done && !_userPage.loading) _loadMoreUsers();
      });
    }, {rootMargin: '1200px 0px 1200px 0px'});
    _vsSentinelObs.observe(_vsSentinel);
  }
  requestAnimationFrame(_vsRefresh);
}

function _vsOnScroll() {
  if (_vsRafPending) return;
  _vsRafPending = true;
  requestAnimationFrame(function() {
    _vsRafPending = false;
    _vsUpdate();
    _mgScroll();
    var btn = document.getElementById('scroll-top-btn');
    if (btn) btn.classList.toggle('show', window.scrollY > 400);
  });
}

function _vsOnResize() {
  requestAnimationFrame(_vsRefresh);
}

function _vsRefresh() {
  var w = _vsWrap.offsetWidth || window.innerWidth || 900;
  var gap = 14;
  var newPerRow = Math.max(1, Math.floor((w + gap) / (280 + gap)));
  if (newPerRow !== _vs.perRow) {
    _vsCache = {};
    _vs.start = -1; _vs.end = -1;
    _vs.perRow = newPerRow;
  }
  _vsGrid.style.gridTemplateColumns = 'repeat(' + newPerRow + ',1fr)';
  _vs.rowH = 180 + 52 + gap;  // fixed: thumbs(180) + info(52) + gap(14) = 246
  var totalRows = Math.ceil((_API_MODE ? (_userPage.total > 0 ? _userPage.total : 0) : _visibleUsers.length) / _vs.perRow);
  _vs.totalRows = totalRows;
  _vsSyncSentinel();
  _vsUpdate();
}

function _vsSyncSentinel() {
  if (!_vsSentinel) return;
  if (!_API_MODE) { _vsSentinel.style.display = 'none'; return; }
  if (_userPage.done) { _vsSentinel.style.display = 'none'; return; }
  _vsSentinel.style.display = '';
}

function _vsUpdate() {
  if (!_vsWrap || document.getElementById('view-cards').style.display === 'none') return;
  var scrollY = window.scrollY;
  var viewH = window.innerHeight;
  var wrapTop = _vsWrap.getBoundingClientRect().top + scrollY;
  var rel = Math.max(0, scrollY - wrapTop);
  var BUFFER = 4;
  var firstRow = Math.max(0, Math.floor(rel / _vs.rowH) - BUFFER);
  var totalRows = _vs.totalRows || Math.ceil(_visibleUsers.length / _vs.perRow);
  var lastRow = Math.min(totalRows, Math.ceil((rel + viewH) / _vs.rowH) + BUFFER);
  var newStart = firstRow * _vs.perRow;
  var newEnd = Math.min(_visibleUsers.length, lastRow * _vs.perRow);

  if (_API_MODE && !_userPage.done && !_userPage.loading) {
    var loadedRows = Math.ceil(_visibleUsers.length / _vs.perRow);
    var visibleBottomPx = lastRow * _vs.rowH;
    var loadedBottomPx = loadedRows * _vs.rowH;
    if (loadedBottomPx - visibleBottomPx < _userPage.scrollSentinel) _loadMoreUsers();
  }

  // Padding-based virtual scroll: set paddingTop/paddingBottom on the grid
  // so the visible cards sit at the correct scroll offset.
  var topPad = firstRow * _vs.rowH;
  var botPad = Math.max(0, totalRows - lastRow) * _vs.rowH;
  _vsGrid.style.paddingTop = topPad + 'px';
  _vsGrid.style.paddingBottom = botPad + 'px';

  if (newStart === _vs.start && newEnd === _vs.end) return;
  var prevStart = _vs.start, prevEnd = _vs.end;
  _vs.start = newStart; _vs.end = newEnd;

  var isFirst = prevStart < 0;
  if (isFirst) {
    _vsGrid.innerHTML = '';
    for (var i = newStart; i < newEnd; i++) {
      if (!_vsCache[i]) _vsCache[i] = _vsCard(i);
      _vsGrid.appendChild(_vsCache[i]);
    }
  } else {
    for (var ri = prevStart; ri < newStart; ri++) {
      var el = _vsCache[ri];
      if (el && el.parentNode) { _vsUnloadThumbs(el); el.parentNode.removeChild(el); }
    }
    for (var ri2 = newEnd; ri2 < prevEnd; ri2++) {
      var el2 = _vsCache[ri2];
      if (el2 && el2.parentNode) { _vsUnloadThumbs(el2); el2.parentNode.removeChild(el2); }
    }
    for (var ai = Math.max(prevEnd, newStart); ai < newEnd; ai++) {
      if (!_vsCache[ai]) _vsCache[ai] = _vsCard(ai);
      _vsGrid.appendChild(_vsCache[ai]);
    }
    var anchor = _vsGrid.firstChild || null;
    for (var pi = Math.min(prevStart, newEnd) - 1; pi >= newStart; pi--) {
      if (!_vsCache[pi]) _vsCache[pi] = _vsCard(pi);
      _vsGrid.insertBefore(_vsCache[pi], anchor);
      anchor = _vsCache[pi];
    }
  }

  _vsEvictCache(newStart, newEnd);
}

function _vsUnloadThumbs(card) {
  if (!card) return;
  var tk = card.querySelector('.card-thumbs');
  if (tk) {
    var imgs = tk.querySelectorAll('img,video');
    imgs.forEach(function(el) {
      el.src = '';
      el.removeAttribute('src');
    });
    tk.innerHTML = '';
    tk._vsLoaded = false;
    try { _vsThumbObs.observe(tk); } catch (e) {}
  }
}

function _vsEvictCache(visStart, visEnd) {
  var keys = Object.keys(_vsCache);
  if (keys.length <= _MAX_USER_CACHE) return;
  var pad = 6;
  var evictStart = visStart - pad;
  var evictEnd = visEnd + pad;
  for (var i = 0; i < keys.length; i++) {
    var k = keys[i];
    var idx = +k;
    if (idx >= evictStart && idx < evictEnd) continue;
    var el = _vsCache[k];
    if (el) {
      _vsUnloadThumbs(el);
      if (el.parentNode) el.parentNode.removeChild(el);
      el.innerHTML = '';
    }
    delete _vsCache[k];
  }
}

function _vsCard(idx) {
  var u = _visibleUsers[idx];
  var card = document.createElement('div');
  card.className = 'card' + (_userSelMode && _userSelSet.has(u.uid) ? ' card-selected' : '');
  card.setAttribute('role', 'button');
  card.setAttribute('tabindex', '0');
  var chk = document.createElement('span');
  chk.className = 'card-sel-check';
  if (_userSelSet.has(u.uid)) chk.textContent = '✓';
  card.appendChild(chk);
  card.onclick = (function(i, us, c, ck) {
    return function() {
      if (_userSelMode) {
        if (_userSelSet.has(us.uid)) {
          _userSelSet.delete(us.uid); c.classList.remove('card-selected'); ck.textContent = '';
        } else {
          _userSelSet.add(us.uid); c.classList.add('card-selected'); ck.textContent = '✓';
        }
        _updateUserSelBar();
      } else { showUser(i); }
    };
  })(idx, u, card, chk);
  card.onkeydown = (function(i) { return function(e) { if (e.key==='Enter'||e.key===' ') showUser(i); }; })(idx);

  var thumbs = document.createElement('div');
  thumbs.className = 'card-thumbs';
  thumbs._vsUser = u;
  if (!thumbs._vsLoaded) _vsThumbObs.observe(thumbs);

   var infoText = document.createElement('div');
   infoText.className = 'card-info-text';
   infoText.innerHTML = '<span class="card-name">' + _hesc(u.display) + '</span>'
     + (u.screen ? '<a class="card-handle" href="https://x.com/' + encodeURIComponent(u.screen) + '" target="_blank" rel="noopener">@' + _hesc(u.screen) + '</a>' : '');
   var badge = document.createElement('span');
   badge.className = 'card-count';
   badge.textContent = _countFiles(u) + ' 张';
   var info = document.createElement('div');
   info.className = 'card-info';
   info.appendChild(infoText); info.appendChild(badge);

  card.appendChild(thumbs); card.appendChild(info);
  card.oncontextmenu = (function(u) {
    return function(e) {
      _showCtxMenu(e, [{label:'删除此用户（含全部媒体）', danger:true, action:function(){_deleteUser(u);}}]);
    };
  })(u);
  return card;
}

var _searchDebounceT = null;
function onSearch(q) {
  q = (q || '').trim();
  if (_API_MODE) {
    if (_searchDebounceT) clearTimeout(_searchDebounceT);
    _searchDebounceT = setTimeout(function() {
      _searchDebounceT = null;
      if (q === _userPage.q && USERS.length > 0) return;
      _userPage.q = q; _resetUserPage();
      _vsRefresh(); _updatePagedTopbarMeta(); _loadMoreUsers();
    }, 250);
    return;
  }
  _visibleUsers = _buildVisibleUsers(q);
  _vsCache = {}; _vs.start = -1; _vs.end = -1;
  _vsRefresh();
  document.getElementById('topbar-meta').textContent =
    _visibleUsers.length + ' 位用户 · ' +
    _visibleUsers.reduce(function(s,u){return s+_countFiles(u);},0) + ' 张媒体';
}

function setFilter(f) {
  _mediaFilter = f;
  document.querySelectorAll('.ft').forEach(function(b) { b.classList.toggle('active', b.dataset.f === f); });
  if (_API_MODE && currentUser && !_favView) {
    currentUser.files = []; currentUser.filesLoaded = false;
    _resetMediaPage(currentUser.uid);
    _mgVS.items = []; _mgVS.start = -1; _mgVS.end = -1; _mgVS.cache = new Map();
    var grid = document.getElementById('media-grid');
    if (grid) { grid.innerHTML = ''; grid.style.paddingTop = ''; grid.style.paddingBottom = ''; }
    _loadMoreMedia().then(function() { _renderDetailGrid(); });
    return;
  }
  _renderDetailGrid();
}

/* ═══════════════════════════════════════════════════════════════════════════
   Media grid virtual scroll
   ═══════════════════════════════════════════════════════════════════════════ */
var _mgVS = { items: [], cols: 1, rowH: 0, rows: 0, start: -1, end: -1, cache: new Map() };

function _mgMeasure(grid) {
  var W = grid.clientWidth || grid.offsetWidth;
  var gap = 4, minW = 200;
  if (window.innerWidth <= 480) minW = 140;
  else if (window.innerWidth <= 768) minW = 160;
  var cols = Math.max(1, Math.floor((W + gap) / (minW + gap)));
  var itemW = (W - gap * (cols - 1)) / cols;
  _mgVS.cols = cols;
  _mgVS.rowH = itemW + gap;
  _mgVS.rows = Math.ceil(_mgVS.items.length / cols);
  grid.style.gridTemplateColumns = 'repeat(' + cols + ',1fr)';
}

function _mgCreateItem(u, item, globalIdx) {
  var ou = item._u || u;
  var div = document.createElement('div');
  div.className = 'media-item' + (_selMode && _selSet.has(item.f) ? ' sel-active' : '');
  var path = _mpath(ou, item.f);
  if (item.t === 'video' && item.ht && _THUMB_BASE) {
    var img = document.createElement('img');
    img.src = _tpath(ou, item.f); img.alt = item.f; img.loading = 'lazy';
    div.appendChild(img);
    var ov = document.createElement('div'); ov.className = 'play-ov'; div.appendChild(ov);
  } else if (item.t === 'video') {
    var v = document.createElement('video');
    v.setAttribute('muted', ''); v.setAttribute('playsinline', ''); v.setAttribute('preload', 'none');
    v.src = path;
    div.appendChild(v);
    var ov2 = document.createElement('div'); ov2.className = 'play-ov'; div.appendChild(ov2);
  } else {
    var img2 = document.createElement('img');
    img2.src = (_THUMB_BASE && item.ht) ? _tpath(ou, item.f) : path;
    img2.alt = item.f; img2.loading = 'lazy';
    div.appendChild(img2);
  }
  if (item.ts) {
    var dateEl = document.createElement('span');
    dateEl.className = 'media-item-date';
    dateEl.textContent = _fmtDate(item.ts);
    div.appendChild(dateEl);
  }
  var heart = document.createElement('span');
  heart.className = 'fav-heart' + (_isFav(ou.uid, item.f) ? ' on' : '');
  heart.textContent = '♥';
  heart.title = '收藏';
  heart.onclick = (function(o, it, h) {
    return function(e) { e.stopPropagation(); _toggleFav(o, it, h); };
  })(ou, item, heart);
  div.appendChild(heart);
  var chk = document.createElement('span');
  chk.className = 'sel-check';
  if (_selSet.has(item.f)) chk.textContent = '✓';
  div.appendChild(chk);
  div.onclick = (function(it, idx, d, ck) {
    return function() {
      if (_selMode) {
        if (_selSet.has(it.f)) { _selSet.delete(it.f); d.classList.remove('sel-active'); ck.textContent = ''; }
        else { _selSet.add(it.f); d.classList.add('sel-active'); ck.textContent = '✓'; }
        _updateSelBar();
      } else { lbOpen(idx); }
    };
  })(item, globalIdx, div, chk);
  div.oncontextmenu = (function(it, o, h) {
    return function(e) {
      if (_favView) {
        _showCtxMenu(e, [{label:'取消收藏', action:function(){ _toggleFav(o, it, h); }}]);
      } else {
        _showCtxMenu(e, [
          {label:(_isFav(o.uid, it.f) ? '取消收藏' : '收藏'), action:function(){ _toggleFav(o, it, h); }},
          {label:'删除此媒体', danger:true, action:function(){ _deleteMedia(o, it); }}
        ]);
      }
    };
  })(item, ou, heart);
  return div;
}

function _mgApplyRange(newStart, newEnd) {
  var mg = _mgVS;
  var grid = document.getElementById('media-grid');
  var u = currentUser;
  if ((!u && !_favView) || !grid) return;
  var firstIdx = newStart * mg.cols;
  var lastIdx = Math.min(mg.items.length - 1, (newEnd + 1) * mg.cols - 1);
  var prevFirst = mg.start < 0 ? firstIdx : mg.start * mg.cols;
  var prevLast = mg.end < 0 ? -1 : Math.min(mg.items.length - 1, (mg.end + 1) * mg.cols - 1);
  for (var ri = prevFirst; ri < firstIdx; ri++) {
    var el = mg.cache.get(ri);
    if (el && el.parentNode) el.parentNode.removeChild(el);
    mg.cache.delete(ri);
  }
  for (var ri2 = lastIdx + 1; ri2 <= prevLast; ri2++) {
    var el2 = mg.cache.get(ri2);
    if (el2 && el2.parentNode) el2.parentNode.removeChild(el2);
    mg.cache.delete(ri2);
  }
  if (mg.start >= 0 && firstIdx < prevFirst) {
    var refNode = grid.firstChild;
    for (var ni = firstIdx; ni < prevFirst && ni <= lastIdx; ni++) {
      if (!mg.cache.has(ni)) {
        var nd = _mgCreateItem(u, mg.items[ni], ni);
        mg.cache.set(ni, nd);
        grid.insertBefore(nd, refNode);
      }
    }
  }
  var appendStart = Math.max(firstIdx, prevLast + 1);
  for (var ai = appendStart; ai <= lastIdx; ai++) {
    if (!mg.cache.has(ai)) {
      var nd2 = _mgCreateItem(u, mg.items[ai], ai);
      mg.cache.set(ai, nd2);
      grid.appendChild(nd2);
    }
  }
  grid.style.paddingTop = (newStart * mg.rowH) + 'px';
  var botRows = Math.max(0, mg.rows - newEnd - 1);
  grid.style.paddingBottom = (botRows * mg.rowH) + 'px';
  mg.start = newStart; mg.end = newEnd;
}

function _mgScroll() {
  if (document.getElementById('view-detail').style.display === 'none') return;
  var mg = _mgVS;
  if (mg.rowH === 0 || mg.cols === 0 || mg.rows === 0) return;
  var grid = document.getElementById('media-grid');
  if (!grid) return;
  var scrollY = window.scrollY;
  var viewH = window.innerHeight;
  var gridTop = grid.getBoundingClientRect().top + scrollY;
  var relScroll = Math.max(0, scrollY - gridTop);
  var BUFFER = 5;
  var newStart = Math.max(0, Math.floor(relScroll / mg.rowH) - BUFFER);
  var newEnd = Math.min(mg.rows - 1, Math.ceil((relScroll + viewH) / mg.rowH) + BUFFER);
  if (_API_MODE && !_favView && currentUser && !_mediaPage.done && !_mediaPage.loading) {
    var visibleBottomPx = (newEnd + 1) * mg.rowH;
    var loadedBottomPx = Math.ceil(mg.items.length / mg.cols) * mg.rowH;
    if (loadedBottomPx - visibleBottomPx < _mediaPage.scrollSentinel) _loadMoreMedia();
  }
  if (newStart === mg.start && newEnd === mg.end) return;
  _mgApplyRange(newStart, newEnd);
}

function _mgInit(files) {
  _mgVS.items = files; _mgVS.start = -1; _mgVS.end = -1;
  _mgVS.cache = new Map(); _mgVS.rowH = 0;
  var grid = document.getElementById('media-grid');
  if (!grid) return;
  grid.style.paddingTop = ''; grid.style.paddingBottom = ''; grid.innerHTML = '';
  grid.classList.toggle('sel-mode', _selMode);
  if (files.length === 0) { _mgVS.rows = 0; _mgVS.cols = 1; _mgEnsureSentinel(); return; }
  _mgMeasure(grid); _mgEnsureSentinel(); _mgScroll();
}

var _mgSentinel = null, _mgSentinelObs = null;
function _mgEnsureSentinel() {
  if (!_API_MODE) return;
  var grid = document.getElementById('media-grid');
  if (!grid || !grid.parentNode) return;
  if (!_mgSentinel) {
    _mgSentinel = document.createElement('div');
    _mgSentinel.id = 'mg-sentinel';
    _mgSentinel.style.cssText = 'width:100%;height:1px;pointer-events:none';
  }
  if (_mgSentinel.parentNode !== grid.parentNode || _mgSentinel.previousSibling !== grid) {
    grid.parentNode.insertBefore(_mgSentinel, grid.nextSibling);
  }
  _mgSentinel.style.display = (_favView || _mediaPage.done) ? 'none' : '';
  if (typeof IntersectionObserver !== 'undefined' && !_mgSentinelObs) {
    _mgSentinelObs = new IntersectionObserver(function(entries) {
      entries.forEach(function(e) {
        if (e.isIntersecting && !_favView && currentUser && !_mediaPage.done && !_mediaPage.loading) _loadMoreMedia();
      });
    }, {rootMargin: '1500px 0px 1500px 0px'});
    _mgSentinelObs.observe(_mgSentinel);
  }
}

function _mgResize() {
  if ((!currentUser && !_favView) || document.getElementById('view-detail').style.display === 'none') return;
  var grid = document.getElementById('media-grid');
  if (!grid || _mgVS.rowH === 0) return;
  var oldCols = _mgVS.cols;
  _mgMeasure(grid);
  if (_mgVS.cols !== oldCols) {
    _mgVS.cache = new Map();
    _mgVS.start = -1; _mgVS.end = -1;
    grid.style.paddingTop = ''; grid.style.paddingBottom = ''; grid.innerHTML = '';
    _mgScroll();
  }
}

function _renderDetailGrid() {
  var src = _favView ? _favItems : (currentUser ? currentUser.files : null);
  if (!src) return;
  var files;
  if (_API_MODE && !_favView && currentUser) { files = src; }
  else { files = _applySortFilter(src); }
  var mediaGrid = document.getElementById('media-grid');
  var groupsEl = document.getElementById('fav-groups');
  if (_favView && _favLayout === 'grouped') {
    if (mediaGrid) {
      mediaGrid.style.display = 'none';
      mediaGrid.style.paddingTop = ''; mediaGrid.style.paddingBottom = '';
      mediaGrid.innerHTML = '';
    }
    _mgVS.items = []; _mgVS.rows = 0; _mgVS.start = -1; _mgVS.end = -1;
    _mgVS.rowH = 0; _mgVS.cache = new Map();
    if (groupsEl) groupsEl.style.display = '';
    _renderFavGrouped(files);
  } else {
    if (groupsEl) { groupsEl.style.display = 'none'; groupsEl.innerHTML = ''; }
    if (mediaGrid) mediaGrid.style.display = '';
    lbFiles = files;
    _mgInit(files);
  }
  var suffix = _mediaFilter !== 'all' ? '（已筛选）' : '';
  var total = (_API_MODE && !_favView && _mediaPage.total > 0) ? _mediaPage.total : files.length;
  var loadedHint = (_API_MODE && !_favView && _mediaPage.loadedCount < total) ? '（已加载 ' + _mediaPage.loadedCount + '）' : '';
  document.getElementById('topbar-meta').textContent = total + ' 张媒体' + suffix + loadedHint;
}

/* ═══════════════════════════════════════════════════════════════════════════
   Init
   ═══════════════════════════════════════════════════════════════════════════ */
document.addEventListener('DOMContentLoaded', function() {
  function _initCommon() {
    _vsInit();
    document.getElementById('ust-wrap').style.display = 'flex';
    _updateFavBadge();
    _dlInit();
  }

  function _initFolder() {
    _visibleUsers = _buildVisibleUsers('');
    _updateTopbarMeta();
    _initCommon();
    if (!USERS.some(function(u) { return u.latest; })) {
      var btn = document.getElementById('ust-recent');
      if (btn) btn.style.display = 'none';
    }
    var hash = location.hash;
    var uid = hash.startsWith('#user-') ? decodeURIComponent(hash.slice(6)) : '';
    if (uid) {
      var idx = _visibleUsers.findIndex(function(u) { return u.uid === uid; });
      if (idx >= 0) {
        history.replaceState({view:'user',uid:uid}, '', location.pathname + location.search + hash);
        showUser(idx, true); return;
      }
    }
    if (hash === '#favorites') {
      history.replaceState({view:'fav'}, '', location.pathname + location.search + hash);
      showFavorites(true); return;
    }
    history.replaceState({view:'cards'}, '', location.pathname + location.search);
  }

  function _initApi() {
    _initCommon();
    var hash = location.hash;
    var targetUid = hash.startsWith('#user-') ? decodeURIComponent(hash.slice(6)) : '';
    var goFav = hash === '#favorites';
    _showPageLoading('正在加载用户列表…');
    _userPage.sort = _userSort; _userPage.q = '';
    _loadMoreUsers().then(function() {
      _hidePageLoading();
      _updatePagedTopbarMeta();
      if (targetUid) {
        var idx = USERS.findIndex(function(u) { return u.uid === targetUid; });
        if (idx >= 0) {
          history.replaceState({view:'user',uid:targetUid}, '', location.pathname + location.search + hash);
          showUser(idx, true); return;
        }
        _showUserByUid(targetUid, true); return;
      }
      if (goFav) {
        history.replaceState({view:'fav'}, '', location.pathname + location.search + hash);
        showFavorites(true); return;
      }
      history.replaceState({view:'cards'}, '', location.pathname + location.search);
    });
  }

  if (_API_MODE) _initApi(); else _initFolder();

  setInterval(function() {
    _vsEvictCache(_vs.start, _vs.end);
    if (_lbPreloadCache) {
      var keys = Object.keys(_lbPreloadCache);
      if (keys.length > 20) _lbPreloadCache = {};
    }
  }, 30000);
});

window.addEventListener('popstate', function(e) {
  var state = e.state || {view:'cards'};
  if (state.view === 'user') {
    if (!_API_MODE) _visibleUsers = _buildVisibleUsers('');
    var idx = _visibleUsers.findIndex(function(u) { return u.uid === state.uid; });
    if (idx >= 0) showUser(idx, true);
    else if (_API_MODE) _showUserByUid(state.uid, true);
    else showCards(true);
  } else if (state.view === 'fav') {
    showFavorites(true);
  } else {
    showCards(true);
  }
});

/* ── Download panel (API mode only) ── */
var _dlCmd = 'user';
var _dlEs = null;

function _dlInit() {
  if (!_API_MODE) return;
  document.getElementById('dl-btn').style.display = 'inline-flex';
  _dlRenderForm();
}

function toggleDlPanel() {
  var panel = document.getElementById('dl-panel');
  var overlay = document.getElementById('dl-overlay');
  var open = panel.classList.toggle('open');
  overlay.classList.toggle('open', open);
  document.body.style.overflow = open ? 'hidden' : '';
}

function dlSelectCmd(cmd) {
  _dlCmd = cmd;
  document.querySelectorAll('.dl-tab').forEach(function(btn) {
    btn.classList.toggle('active', btn.dataset.cmd === cmd);
  });
  _dlRenderForm();
}

function _dlRenderForm() {
  var el = document.getElementById('dl-form');
  if (_dlCmd === 'user') {
    el.innerHTML =
      '<div class="dl-field"><label>用户名</label>' +
      '<input type="text" id="dl-username" placeholder="@handle"></div>' +
      '<div class="dl-field"><label>限制数量 (0=全部)</label>' +
      '<input type="number" id="dl-limit" value="0" min="0"></div>' +
      '<label class="dl-check-row"><input type="checkbox" id="dl-full"> 完整重新扫描 (--full)</label>' +
      '<div class="dl-field"><label>媒体类型</label>' +
      '<div class="dl-radio-row">' +
      '<label><input type="radio" name="dl-mt" value="all" checked> 全部</label>' +
      '<label><input type="radio" name="dl-mt" value="image"> 仅图片</label>' +
      '<label><input type="radio" name="dl-mt" value="video"> 仅视频</label>' +
      '</div></div>';
  } else if (_dlCmd === 'tweet') {
    el.innerHTML =
      '<div class="dl-field"><label>推文ID或URL（每行一个）</label>' +
      '<textarea id="dl-ids" placeholder="1234567890&#10;https://x.com/user/status/..."></textarea></div>' +
      '<div class="dl-field"><label>媒体类型</label>' +
      '<div class="dl-radio-row">' +
      '<label><input type="radio" name="dl-mt" value="all" checked> 全部</label>' +
      '<label><input type="radio" name="dl-mt" value="image"> 仅图片</label>' +
      '<label><input type="radio" name="dl-mt" value="video"> 仅视频</label>' +
      '</div></div>';
  } else if (_dlCmd === 'likes') {
    el.innerHTML =
      '<div class="dl-field"><label>用户名（留空=从配置读取）</label>' +
      '<input type="text" id="dl-me" placeholder="@handle (可选)"></div>' +
      '<div class="dl-field"><label>限制数量 (0=全部)</label>' +
      '<input type="number" id="dl-limit" value="0" min="0"></div>' +
      '<label class="dl-check-row"><input type="checkbox" id="dl-full"> 完整重新扫描 (--full)</label>' +
      '<div class="dl-field"><label>媒体类型</label>' +
      '<div class="dl-radio-row">' +
      '<label><input type="radio" name="dl-mt" value="all" checked> 全部</label>' +
      '<label><input type="radio" name="dl-mt" value="image"> 仅图片</label>' +
      '<label><input type="radio" name="dl-mt" value="video"> 仅视频</label>' +
      '</div></div>';
  } else if (_dlCmd === 'merge-db') {
    el.innerHTML =
      '<div class="dl-field"><label>源DB文件路径</label>' +
      '<input type="text" id="dl-src" placeholder="/path/to/source.db"></div>';
  }
}

function _dlGetArgs() {
  var args = {};
  var mt = document.querySelector('input[name="dl-mt"]:checked');
  if (mt) args.media_type = mt.value === 'all' ? '' : mt.value;
  if (_dlCmd === 'user') {
    args.username = (document.getElementById('dl-username') || {}).value || '';
    args.limit = parseInt((document.getElementById('dl-limit') || {}).value || '0', 10) || 0;
    args.full = !!(document.getElementById('dl-full') || {}).checked;
  } else if (_dlCmd === 'tweet') {
    args.ids = (document.getElementById('dl-ids') || {}).value || '';
  } else if (_dlCmd === 'likes') {
    args.me = (document.getElementById('dl-me') || {}).value || '';
    args.limit = parseInt((document.getElementById('dl-limit') || {}).value || '0', 10) || 0;
    args.full = !!(document.getElementById('dl-full') || {}).checked;
  } else if (_dlCmd === 'merge-db') {
    args.src = (document.getElementById('dl-src') || {}).value || '';
  }
  return args;
}

function dlStart() {
  var log = document.getElementById('dl-log');
  var btn = document.getElementById('dl-start-btn');
  var status = document.getElementById('dl-status');
  log.innerHTML = ''; btn.disabled = true;
  status.textContent = '⏳ 运行中…';
  _dlSetStatus(true);
  fetch('/api/task/start', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({cmd: _dlCmd, args: _dlGetArgs()}),
  }).then(function(r) { return r.json(); }).then(function(data) {
    if (data.error) {
      _dlAppendLog('❌ ' + data.error, 'dl-err');
      _dlSetStatus(false, null); return;
    }
    _dlConnectStream();
  }).catch(function(err) {
    _dlAppendLog('❌ 网络错误: ' + err, 'dl-err');
    _dlSetStatus(false, null);
  });
}

function _dlConnectStream() {
  if (_dlEs) { _dlEs.close(); _dlEs = null; }
  var es = new EventSource('/api/task/stream');
  _dlEs = es;
  es.onmessage = function(e) { _dlAppendLog(e.data, ''); };
  es.addEventListener('done', function(e) {
    var payload = JSON.parse(e.data || '{}');
    var code = payload.exit;
    if (code === 0) _dlAppendLog('✅ 完成 (exit 0)', 'dl-ok');
    else _dlAppendLog('❌ 退出码: ' + code, 'dl-err');
    _dlSetStatus(false, code); es.close(); _dlEs = null;
  });
  es.addEventListener('ping', function() {});
  es.onerror = function() {
    if (es.readyState === EventSource.CLOSED) { _dlSetStatus(false, null); _dlEs = null; }
  };
}

function _stripAnsi(text) {
  var s = text
    .replace(/\x1b\[[\x30-\x3f]*[\x20-\x2f]*[\x40-\x7e]/g, '')
    .replace(/\x1b[\x20-\x2f]*[\x40-\x5e\x60-\x7e]/g, '');
  return s.split('\n').map(function(line) {
    var parts = line.split('\r');
    return parts[parts.length - 1].trim();
  }).join('\n');
}

function _dlAppendLog(text, cls) {
  if (!text && text !== 0) return;
  var log = document.getElementById('dl-log');
  var clean = _stripAnsi(String(text));
  clean.split('\n').forEach(function(line) {
    if (line === '') return;
    var div = document.createElement('div');
    if (cls) div.className = cls;
    div.textContent = line;
    log.appendChild(div);
  });
  log.scrollTop = log.scrollHeight;
}

function _dlSetStatus(running, code) {
  var btn = document.getElementById('dl-start-btn');
  var status = document.getElementById('dl-status');
  var topbarRefresh = document.getElementById('dl-gallery-refresh-btn');
  var panelRefresh = document.getElementById('dl-panel-refresh-btn');
  btn.disabled = running;
  if (running) {
    status.textContent = '⏳ 运行中…';
    if (topbarRefresh) topbarRefresh.style.display = 'none';
    if (panelRefresh) panelRefresh.style.display = 'none';
  } else if (code === null || code === undefined) {
    status.textContent = '空闲';
  } else if (code === 0) {
    status.textContent = '✅ 完成';
    if (topbarRefresh) topbarRefresh.style.display = 'inline-flex';
    if (panelRefresh) panelRefresh.style.display = 'inline-flex';
  } else {
    status.textContent = '❌ 失败 (' + code + ')';
  }
}

function dlRefreshGallery() { location.reload(); }

/* ═══════════════════════════════════════════════════════════════════════════
   搜索 — CLIP 向量检索（文本和图片）
   ═══════════════════════════════════════════════════════════════════════════ */
var _searchTab = 'text';
var _searchTimer = null;
var _modelReady = false;

function openSearch() {
  document.getElementById('search-overlay').style.display = 'flex';
  document.getElementById('search-text-input').value = '';
  document.getElementById('search-results').innerHTML = '';
  document.getElementById('search-preview').style.display = 'none';
  document.getElementById('search-drop-zone').style.display = '';
  document.getElementById('search-file-input').value = '';
  document.getElementById('search-text-input').disabled = true;
  setTimeout(function() { document.getElementById('search-text-input').focus(); }, 100);
  if (!_modelReady) _warmupModel();
}

function closeSearch() {
  document.getElementById('search-overlay').style.display = 'none';
}

function _warmupModel() {
  document.getElementById('search-results').innerHTML =
    '<div id="search-loading"><div class="search-spinner"></div>正在加载搜索模型，首次约需 5-10 秒…</div>';
  fetch('/api/warmup-model')
    .then(function(r) { return r.json(); })
    .then(function(data) {
      if (data.status === 'disabled') {
        _modelReady = false;
        document.getElementById('search-results').innerHTML =
          '<div style="padding:60px 20px;text-align:center;color:#7A7164;font-size:14px;line-height:1.8">' +
          '搜索功能未启用<br><span style="font-size:12px;color:#4A4035">在配置文件中设置 <code style="background:rgba(201,168,76,.1);padding:2px 6px;border-radius:4px;color:#C9A84C">"vector_mode": true</code> 以启用</span></div>';
        return;
      }
      _modelReady = true;
      document.getElementById('search-text-input').disabled = false;
      document.getElementById('search-results').innerHTML = '';
      document.getElementById('search-text-input').focus();
    })
    .catch(function() {
      document.getElementById('search-results').innerHTML =
        '<div style="padding:40px;text-align:center;color:#C43535">模型加载失败，请刷新页面重试</div>';
    });
}

function switchSearchTab(tab) {
  _searchTab = tab;
  document.querySelectorAll('#search-tabs .st').forEach(function(b) {
    b.classList.toggle('active', b.dataset.st === tab);
  });
  document.getElementById('search-text-panel').style.display = tab === 'text' ? '' : 'none';
  document.getElementById('search-image-panel').style.display = tab === 'image' ? '' : 'none';
  document.getElementById('search-results').innerHTML = '';
}

function onSearchInput(q) {
  if (!_modelReady) return;
  if (_searchTimer) clearTimeout(_searchTimer);
  _searchTimer = setTimeout(function() {
    _searchTimer = null;
    q = q.trim();
    if (!q) { document.getElementById('search-results').innerHTML = ''; return; }
    _showSearchLoading();
    fetch('/api/search?q=' + encodeURIComponent(q) + '&limit=100')
      .then(function(r) { return r.json(); })
      .then(function(data) { _renderSearchResults(data.items || []); })
      .catch(function() { _showSearchError(); });
  }, 400);
}

function onSearchImageSelect(input) {
  var file = input.files[0];
  if (!file) return;
  var reader = new FileReader();
  reader.onload = function(e) {
    var preview = document.getElementById('search-preview');
    preview.src = e.target.result;
    preview.style.display = 'block';
    document.getElementById('search-drop-zone').style.display = 'none';
    _searchByImage(file);
  };
  reader.readAsDataURL(file);
}

function _searchByImage(file) {
  if (!_modelReady) return;
  _showSearchLoading();
  var xhr = new XMLHttpRequest();
  xhr.open('POST', '/api/search-image?limit=100', true);
  xhr.setRequestHeader('Content-Type', file.type || 'application/octet-stream');
  xhr.timeout = 120000;
  xhr.onload = function() {
    if (xhr.status === 200) {
      try {
        var data = JSON.parse(xhr.responseText);
        _renderSearchResults(data.items || []);
      } catch(e) { _showSearchError('解析响应失败'); }
    } else {
      try {
        var err = JSON.parse(xhr.responseText);
        _showSearchError(err.error || '搜索失败 (' + xhr.status + ')');
      } catch(e) { _showSearchError('搜索失败 (' + xhr.status + ')'); }
    }
  };
  xhr.onerror = function() { _showSearchError('网络错误，请重试'); };
  xhr.ontimeout = function() { _showSearchError('搜索超时，请稍后重试'); };
  xhr.send(file);
}

function _showSearchLoading() {
  document.getElementById('search-results').innerHTML =
    '<div id="search-loading"><div class="search-spinner"></div>搜索中…</div>';
}

function _showSearchError(msg) {
  document.getElementById('search-results').innerHTML =
    '<div style="padding:40px;text-align:center;color:#C43535">' + (msg || '搜索失败') + '</div>';
}

function _renderSearchResults(items) {
  var el = document.getElementById('search-results');
  if (items.length === 0) {
    el.innerHTML = '<div style="padding:40px;text-align:center;color:#7A7164">没有找到结果</div>';
    return;
  }
  var html = '<div class="media-grid">';
  items.forEach(function(item) {
    var u = {uid: item.uid};
    var thumbPath = _tpath(u, item.f);
    if (!thumbPath || !_THUMB_BASE) thumbPath = _mpath(u, item.f);
    var score = item.score ? Math.round(item.score * 100) : '';
    html += '<div class="media-item" onclick="openSearchResult(' + _hesc(JSON.stringify(JSON.stringify(item))) + ')">';
    html += '<img src="' + thumbPath + '" loading="lazy" alt="' + _hesc(item.f) + '">';
    if (item.t === 'video') html += '<div class="play-ov"></div>';
    if (score) {
      html += '<span class="media-item-date" style="opacity:1">相关度 ' + score + '%</span>';
    }
    html += '</div>';
  });
  html += '</div>';
  el.innerHTML = html;
}

function openSearchResult(jsonStr) {
  var item = JSON.parse(jsonStr);
  closeSearch();
  var u = _visibleUsers.find(function(v) { return v.uid === item.uid; });
  if (!u && _API_MODE) {
    _showUserByUid(item.uid, false);
    return;
  }
  if (u) {
    var idx = _visibleUsers.indexOf(u);
    showUser(idx, false);
  }
}
