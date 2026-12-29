/* Only a local, bundled page runs in this WebView. No API token or chat messages cross it. */
(() => {
 'use strict';
 const id = new URL(location.href).searchParams.get('room');
 const api = window.EmoiWhisperDevice;
 if (!id || !/^[A-Za-z0-9_-]{1,80}$/.test(id)) return;
 api.open(id);
 const dialog = document.querySelector('dialog');
 const update = () => window.EmoiPanel.resize(dialog.isConnected ? (dialog.open ? 'open' : 'dock') : 'close');
 new MutationObserver(update).observe(document.body,{childList:true,attributes:true,subtree:true,attributeFilter:['open']});
 update();
})();
