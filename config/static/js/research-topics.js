(function () {
  var source = document.getElementById("research-topic-translations");
  var translations = source ? JSON.parse(source.textContent) : {};
  var languageLinks = document.querySelectorAll(".language-options [data-language-index-url]");
  var topics = document.querySelectorAll(".research-topic");
  var openTopics = [];

  function updateLanguageLinks() {
    var active = openTopics[openTopics.length - 1];
    var urls = (active && translations[active.id]) || {};
    for (var index = 0; index < languageLinks.length; index += 1) {
      var link = languageLinks[index];
      link.href = urls[link.hreflang] || link.getAttribute("data-language-index-url");
    }
  }

  function recordTopic(topic) {
    var previous = openTopics.indexOf(topic);
    if (previous !== -1) openTopics.splice(previous, 1);
    if (topic.open) openTopics.push(topic);
    updateLanguageLinks();
  }

  function revealLinkedTopic() {
    var topic = document.getElementById(window.location.hash.slice(1));
    if (topic && topic.classList.contains("research-topic")) {
      topic.open = true;
      recordTopic(topic);
    }
  }

  for (var index = 0; index < topics.length; index += 1) {
    var topic = topics[index];
    if (topic.open) openTopics.push(topic);
    topic.addEventListener("toggle", function (event) {
      recordTopic(event.currentTarget);
    });
  }

  updateLanguageLinks();
  revealLinkedTopic();
  window.addEventListener("hashchange", revealLinkedTopic);
}());
