// Main page section renderers.

function renderFriends(data) {
  var html = '<div class="friends-label">FRIEND</div>';
  data.forEach((f, i) => {
    var href = safeExternalUrl(f.url);
    if (href) { html += '<a href="' + htmlEncode(href) + '">' + htmlEncode(f.name) + '</a>'; }
    else { html += '<span>' + htmlEncode(f.name) + '</span>'; }
  });
  return html;
}

function renderMusic(data) {
  return data.map(function(m) {
    var cover = typeof m.cover === 'string' && /^images\/music\/[a-zA-Z0-9_-]+\.(jpg|jpeg|png|webp|gif)$/i.test(m.cover) ? m.cover : '';
    return '<article class="shelf-card music-row" data-src="music/' + htmlEncode(m.filename) + '" data-title="' + htmlEncode(m.title) + '" data-artist="' + htmlEncode(m.artist) + '">' +
      '<button type="button" class="shelf-card-button music-card-button">' +
      '<span class="shelf-cover music-cover"><span class="shelf-cover-placeholder">' + htmlEncode(m.title) + '</span>' +
      (cover ? '<img src="' + htmlEncode(cover) + '" alt="' + htmlEncode(m.title) + '封面" loading="lazy">' : '') +
      '<span class="music-play" aria-hidden="true">▶</span></span>' +
      '<span class="shelf-title title">' + htmlEncode(m.title) + '</span>' +
      '<span class="shelf-excerpt artist">' + htmlEncode([m.artist, m.album].filter(Boolean).join(' · ')) + '</span>' +
      '<span class="time"></span></button></article>';
  }).join('');
}

function renderContact(data) {
  return data.map(c => {
    var inner = '<span class="value">' + htmlEncode(c.label) + ' <span style="color:#999;font-weight:400;">' + htmlEncode(c.handle) + '</span></span>';
    var url = safeExternalUrl(c.url);
    if (url) {
      return '<a href="' + htmlEncode(url) + '" target="_blank" rel="noopener noreferrer" class="contact-row">' + inner + '<span class="arr">→</span></a>';
    }
    return '<div class="contact-row">' + inner + '</div>';
  }).join('');
}

function renderStack(data) {
  var colors = ['#ff4d4d','#ff6d00','#ffb800','#0066ff','#00c853','#9c27b0'];
  return data.map(function(c, i) {
    return '<span class="stack-chip" style="--chip-color:' + colors[i % 6] + '">' + htmlEncode(c) + '</span>';
  }).join('');
}
