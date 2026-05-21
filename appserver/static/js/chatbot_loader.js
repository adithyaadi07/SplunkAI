/**
 * chatbot_loader.js (v4)
 * Injects the chatbot iframe into #sai-root once the panel is ready.
 * Uses __raw endpoint for direct splunkd access.
 */
require(['jquery', 'splunkjs/mvc'], function ($, mvc) {
    'use strict';

    function inject() {
        var $root = $('#sai-root');
        if (!$root.length) {
            setTimeout(inject, 200);
            return;
        }
        // Build the iframe URL using the current page's locale
        var locale = window.location.pathname.split('/')[1] || 'en-US';
        // Use v4 HTML with index dropdown and cache bust timestamp
        var src = '/' + locale + '/static/app/splunk_chatbot/chatbot_v4.html?t=' + Date.now();
        console.log('[SAI Loader] Injecting iframe:', src);
        $root.html(
            '<iframe src="' + src + '" ' +
            'style="width:100%;height:100%;border:none;display:block;" ' +
            'allowfullscreen></iframe>'
        );
    }

    $(document).ready(function () {
        console.log('[SAI Loader] Ready, waiting to inject...');
        setTimeout(inject, 300);
    });
});
