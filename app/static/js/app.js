// Pequenos ajustes de uso. A página funciona sem JavaScript.
(function () {
  // Mostra os nomes dos arquivos escolhidos e marca a área ao arrastar.
  document.querySelectorAll(".envio").forEach(function (zona) {
    var input = zona.querySelector('input[type="file"]');
    var saida = zona.querySelector(".escolhidos");
    if (!input) return;
    input.addEventListener("change", function () {
      var nomes = Array.prototype.map.call(input.files, function (f) { return f.name; });
      if (saida) saida.textContent = nomes.length ? "Selecionado: " + nomes.join(", ") : "";
    });
    ["dragenter", "dragover"].forEach(function (ev) {
      zona.addEventListener(ev, function () { zona.classList.add("arrastando"); });
    });
    ["dragleave", "drop"].forEach(function (ev) {
      zona.addEventListener(ev, function () { zona.classList.remove("arrastando"); });
    });
  });

  // Confirmação antes de ações sem volta.
  document.querySelectorAll("form[data-confirmar]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (!window.confirm(form.getAttribute("data-confirmar"))) e.preventDefault();
    });
  });

  // Envia o código assim que os 6 dígitos forem digitados (ou colados).
  var codigo = document.querySelector("input.codigo");
  if (codigo) {
    codigo.addEventListener("input", function () {
      var digitos = codigo.value.replace(/\D/g, "");
      if (digitos.length === 6 && codigo.form && !codigo.form.dataset.enviado) {
        codigo.form.dataset.enviado = "1";
        codigo.form.submit();
      }
    });
  }

  // Filtros de lançamentos aplicam ao mudar.
  document.querySelectorAll("form.filtros select").forEach(function (sel) {
    sel.addEventListener("change", function () { sel.form.submit(); });
  });
  document.querySelectorAll("form.filtros button").forEach(function (b) { b.hidden = true; });

  // Deixa o mês selecionado visível na faixa de meses.
  var ativo = document.querySelector('.meses a[aria-current="true"]');
  if (ativo && ativo.scrollIntoView) ativo.scrollIntoView({ block: "nearest", inline: "center" });

  // Botão desabilitado durante o envio, para não mandar duas vezes.
  document.querySelectorAll("form[data-enviando]").forEach(function (form) {
    form.addEventListener("submit", function () {
      var b = form.querySelector('button[type="submit"]');
      if (b) { b.disabled = true; b.textContent = form.getAttribute("data-enviando"); }
    });
  });
})();
