// ── Immediate diagnostic (runs before require, no jQuery needed) ──────────
(function () {
  function injectUI() {
    var root = document.getElementById('sai-root');
    if (!root) {
      // Try to find panel container and inject there as fallback
      var panels = document.querySelectorAll('.panel-body,.panel-element-row,section');
      for (var i = 0; i < panels.length; i++) {
        var d = document.createElement('div');
        d.id = 'sai-root';
        panels[i].appendChild(d);
        root = d;
        break;
      }
    }
    if (root && !root.getAttribute('data-chatbot-init')) {
      root.setAttribute('data-chatbot-init', '1');
      root.innerHTML = '<div style="padding:20px;color:#9fa8cc;font-family:sans-serif;background:#1a1d2b;border-radius:8px;">' +
        '<p style="color:#65d06e;font-size:14px;margin:0 0 8px">&#x2705; chatbot.js loaded — building UI...</p>' +
        '<p style="font-size:12px;margin:0;color:#666e90">If this message stays, jQuery or splunkjs/mvc failed to load.</p>' +
        '</div>';
    }
  }
  // Run immediately and again after short delay
  injectUI();
  setTimeout(injectUI, 500);
  setTimeout(injectUI, 1500);
})();
/**
 * chatbot.js  -  Splunk AI Chatbot frontend
 * Loaded via script="js/chatbot.js" in Simple XML dashboard.
 * Full UI built in JS; dashboard only needs: <div id="sai-root"></div>
 */

require(['jquery', 'splunkjs/mvc'], function ($, mvc) {
  'use strict';

  var APP_NAME        = 'splunk_chatbot';
  var CHAT_ENDPOINT   = 'services/chatbot_chat';
  var HEALTH_ENDPOINT = 'services/chatbot_health';
  var MAX_HISTORY     = 20;

  var conversationHistory = [];
  var sessionId = 'sai_' + Date.now() + '_' + Math.random().toString(36).slice(2);
  var isThinking = false;
  var splunkService = null;

  // Poll for #sai-root - Splunk renders panels async
  var _attempts = 0;
  function waitForRoot() {
    _attempts++;
    var $root = $('#sai-root');
    if ($root.length) {
      console.log('[ChatBot] #sai-root found after ' + _attempts + ' poll(s).');
      try { splunkService = mvc.createService({ owner: 'nobody' }); } catch (e) {}
      buildUI($root);
    } else if (_attempts < 40) {
      setTimeout(waitForRoot, 500);
    } else {
      console.error('[ChatBot] #sai-root not found. Check dashboard XML and web.conf.');
    }
  }

  $(function () {
    console.log('[ChatBot] Loaded. Polling for #sai-root...');
    setTimeout(waitForRoot, 300);
  });

  function buildUI($root) {
    $root.html(
      '<div class="sai-header">' +
        '<span class="sai-logo">\uD83E\uDD16</span>' +
        '<div class="sai-header-text">' +
          '<h1>Splunk AI Assistant</h1>' +
          '<p>Powered by Azure OpenAI &amp; Splunk Search</p>' +
        '</div>' +
        '<div class="sai-header-actions">' +
          '<button id="sai-clear-btn" title="Clear">\uD83D\uDDD1 New Chat</button>' +
          '<span id="sai-status" class="sai-status-dot sai-status-ok" title="Connected"></span>' +
        '</div>' +
      '</div>' +
      '<div id="sai-suggestions">' +
        '<p class="sai-suggestions-label">Try asking...</p>' +
        '<div class="sai-chips">' +
          '<button class="sai-chip" data-msg="Show me the top 10 error events in the last 24 hours">Top errors (24h)</button>' +
          '<button class="sai-chip" data-msg="How many events per sourcetype in the last hour?">Events by sourcetype</button>' +
          '<button class="sai-chip" data-msg="List failed login attempts in the last 7 days grouped by user">Failed logins</button>' +
          '<button class="sai-chip" data-msg="What indexes are available and how many events are in each?">Available indexes</button>' +
          '<button class="sai-chip" data-msg="Create a report of HTTP 5xx errors by host in the last 24 hours">HTTP 5xx errors</button>' +
        '</div>' +
      '</div>' +
      '<div id="sai-messages" role="log" aria-live="polite"></div>' +
      '<div id="sai-typing" class="sai-typing-indicator" style="display:none"><span></span><span></span><span></span></div>' +
      '<div class="sai-input-area">' +
        '<textarea id="sai-input" rows="2" placeholder="Ask anything about your Splunk data..." maxlength="4000"></textarea>' +
        '<button id="sai-send-btn">\u27A4</button>' +
      '</div>' +
      '<div class="sai-footer">Press Ctrl+Enter to send &nbsp;&bull;&nbsp; Results fetched live from Splunk</div>'
    );

    bindEvents($root);
    if (splunkService) checkHealth();
    $('#sai-input').focus();
    console.log('[ChatBot] UI built.');
  }

  function bindEvents($root) {
    $root.on('click', '#sai-send-btn', onSend);
    $root.on('click', '#sai-clear-btn', onClear);
    $root.on('click', '.sai-chip', function () {
      $('#sai-input').val($(this).data('msg')).trigger('input');
      onSend();
    });
    $root.on('keydown', '#sai-input', function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); onSend(); }
    });
    $root.on('input', '#sai-input', function () {
      this.style.height = 'auto';
      this.style.height = Math.min(this.scrollHeight, 120) + 'px';
    });
  }

  function checkHealth() {
    splunkService.request(HEALTH_ENDPOINT, 'GET', null, null, null, {}, function (err) {
      $('#sai-status')
        .removeClass('sai-status-ok sai-status-err sai-status-busy')
        .addClass(err ? 'sai-status-err' : 'sai-status-ok')
        .attr('title', err ? 'Backend error' : 'Connected');
    });
  }

  function onSend() {
    if (isThinking) return;
    var message = $('#sai-input').val().trim();
    if (!message) return;
    $('#sai-suggestions').hide();
    appendUserMessage(message);
    $('#sai-input').val('').css('height', 'auto');
    setThinking(true);

    if (!splunkService) { appendErrorMessage('Splunk service unavailable. Refresh the page.'); setThinking(false); return; }

    var body = JSON.stringify({ message: message, session_id: sessionId, conversation_history: conversationHistory.slice(-MAX_HISTORY) });
    splunkService.request(CHAT_ENDPOINT, 'POST', null, body, 'application/json', { 'Content-Type': 'application/json' }, function (err, response) {
      setThinking(false);
      if (err) { appendErrorMessage('Request failed: ' + (err.status || 'network error')); return; }
      var data;
      try { data = typeof response.data === 'string' ? JSON.parse(response.data) : response.data; }
      catch (_) { appendErrorMessage('Could not parse server response.'); return; }
      if (data.error) { appendErrorMessage(data.error); return; }
      conversationHistory.push({ role: 'user', content: message });
      conversationHistory.push({ role: 'assistant', content: data.response || '' });
      appendAssistantMessage(data);
    });
  }

  function onClear() { conversationHistory = []; $('#sai-messages').empty(); $('#sai-suggestions').show(); $('#sai-input').focus(); }

  function appendUserMessage(text) {
    $('#sai-messages').append($('<div class="sai-msg sai-msg-user">').append(
      $('<div class="sai-avatar sai-avatar-user">').text('\uD83D\uDC64'),
      $('<div>').append($('<div class="sai-bubble">').text(text), $('<div class="sai-msg-meta">').text(formatTime(new Date())))
    ));
    scrollToBottom();
  }

  function appendAssistantMessage(data) {
    var $c = $('<div>');
    if (data.response) $c.append($('<div class="sai-bubble">').html(renderMarkdown(data.response)));
    if (data.spl_query) $c.append(buildSplPanel(data.spl_query));
    if (data.has_data && data.search_results) $c.append(buildResultsPanel(data.search_results));
    $c.append($('<div class="sai-msg-meta">').text(formatTime(new Date())));
    $('#sai-messages').append($('<div class="sai-msg sai-msg-assistant">').append(
      $('<div class="sai-avatar sai-avatar-assistant">').text('\uD83E\uDD16'), $c
    ));
    scrollToBottom();
  }

  function appendErrorMessage(text) {
    $('#sai-messages').append($('<div class="sai-msg sai-msg-error">').append(
      $('<div class="sai-avatar sai-avatar-error">').text('\u26A0'), $('<div class="sai-bubble">').text('Error: ' + text)
    ));
    scrollToBottom();
  }

  function buildSplPanel(splQuery) {
    var collapsed = false;
    var $body = $('<div class="sai-spl-body">').text(splQuery);
    var $toggle = $('<span class="sai-spl-toggle">').html('&#x25B2;');
    var $copy = $('<button class="sai-copy-btn">Copy</button>');
    var $h = $('<div class="sai-spl-header">').append($('<span>').text('\uD83D\uDD0D SPL Query'), $copy, $toggle);
    $copy.on('click', function (e) { e.stopPropagation(); copyToClipboard(splQuery, $copy); });
    $h.on('click', function () { collapsed = !collapsed; $body.toggle(!collapsed); $toggle.html(collapsed ? '&#x25BC;' : '&#x25B2;'); });
    return $('<div class="sai-spl-panel">').append($h, $body);
  }

  function buildResultsPanel(sr) {
    var rows = sr.results || [], count = sr.result_count || rows.length, total = sr.total_event_count || count, collapsed = false;
    var $toggle = $('<span class="sai-results-toggle">').html('&#x25B2;');
    var label = count + ' result' + (count !== 1 ? 's' : '') + (total > count ? ' of ' + total : '');
    var $h = $('<div class="sai-results-header">').append($('<span>').text('\uD83D\uDCC8 ' + label), $toggle);
    var $bw = $('<div class="sai-results-body">');
    if (!rows.length) { $bw.append($('<div class="sai-no-results">').text('No results.')); }
    else {
      var cols = [], seen = {};
      rows.forEach(function (r) { Object.keys(r).forEach(function (k) { if (!seen[k]) { seen[k]=true; cols.push(k); } }); });
      var $t = $('<table>'), $thead = $('<tr>');
      cols.forEach(function (c) { $thead.append($('<th>').text(c)); });
      $t.append($('<thead>').append($thead));
      var $tb = $('<tbody>');
      rows.forEach(function (r) {
        var $tr = $('<tr>');
        cols.forEach(function (c) { var v = r[c] != null ? String(r[c]) : ''; $tr.append($('<td>').text(v).attr('title', v)); });
        $tb.append($tr);
      });
      $t.append($tb); $bw.append($t);
    }
    $h.on('click', function () { collapsed = !collapsed; $bw.toggle(!collapsed); $toggle.html(collapsed ? '&#x25BC;' : '&#x25B2;'); });
    return $('<div class="sai-results-panel">').append($h, $bw);
  }

  function renderMarkdown(md) {
    if (!md) return '';
    var s = md.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
    s = s.replace(/```[\w]*\n?([\s\S]*?)```/g, function(_,c){return '<pre><code>'+c.trim()+'</code></pre>';});
    s = s.replace(/`([^`]+)`/g,'<code>$1</code>');
    s = s.replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>');
    s = s.replace(/\*([^*]+)\*/g,'<em>$1</em>');
    s = s.replace(/^### (.+)$/gm,'<h3>$1</h3>').replace(/^## (.+)$/gm,'<h2>$1</h2>').replace(/^# (.+)$/gm,'<h1>$1</h1>');
    s = s.replace(/^[-*] (.+)$/gm,'<li>$1</li>').replace(/(<li>[\s\S]+?<\/li>)/g,'<ul>$1</ul>');
    s = s.split(/\n{2,}/).map(function(b){b=b.trim();if(!b||/^<(h[1-6]|ul|pre|hr)/.test(b))return b;return '<p>'+b.replace(/\n/g,'<br>')+'</p>';}).join('');
    return s;
  }

  function setThinking(v) {
    isThinking=v; $('#sai-send-btn').prop('disabled',v); $('#sai-typing').toggle(v);
    $('#sai-status').removeClass('sai-status-ok sai-status-err sai-status-busy').addClass(v?'sai-status-busy':'sai-status-ok');
    if(v) scrollToBottom();
  }
  function scrollToBottom() { var el=document.getElementById('sai-messages'); if(el) el.scrollTop=el.scrollHeight; }
  function formatTime(d) { return d.toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}); }
  function copyToClipboard(text,$btn) {
    var done=function(){$btn.text('Copied!');setTimeout(function(){$btn.text('Copy');},1500);};
    if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(text).then(done);}
    else{var ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.top='-9999px';document.body.appendChild(ta);ta.select();document.execCommand('copy');document.body.removeChild(ta);done();}
  }

});

