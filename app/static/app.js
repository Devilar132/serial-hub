(function () {
  var modal = document.getElementById("app-modal");
  if (!modal) return;

  var titleEl = document.getElementById("app-modal-title");
  var bodyEl = document.getElementById("app-modal-body");
  var confirmBtn = modal.querySelector("[data-modal-confirm]");
  var cancelBtn = modal.querySelector("[data-modal-cancel]");
  var backdrop = modal.querySelector("[data-modal-backdrop]");
  var pendingAction = null;

  function openModal(options) {
    titleEl.textContent = options.title || "Confirmar";
    bodyEl.textContent = options.message || "Deseja continuar?";
    confirmBtn.textContent = options.confirmLabel || "Confirmar";
    confirmBtn.className = options.danger ? "btn btn-danger" : "btn";
    modal.classList.add("is-open");
    modal.setAttribute("aria-hidden", "false");
    document.body.classList.add("modal-open");
    cancelBtn.focus();
  }

  function closeModal() {
    modal.classList.remove("is-open");
    modal.setAttribute("aria-hidden", "true");
    document.body.classList.remove("modal-open");
    pendingAction = null;
  }

  function readConfirmOptions(el) {
    return {
      title: el.getAttribute("data-confirm-title") || "Confirmar",
      message: el.getAttribute("data-confirm") || "Deseja continuar?",
      danger: el.hasAttribute("data-confirm-danger"),
      confirmLabel: el.getAttribute("data-confirm-ok") || "Confirmar",
    };
  }

  confirmBtn.addEventListener("click", function () {
    if (pendingAction) pendingAction();
    closeModal();
  });
  cancelBtn.addEventListener("click", closeModal);
  backdrop.addEventListener("click", closeModal);

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && modal.classList.contains("is-open")) closeModal();
  });

  document.addEventListener(
    "submit",
    function (e) {
      var form = e.target;
      if (!form.matches || !form.matches("form[data-confirm]")) return;
      e.preventDefault();
      pendingAction = function () {
        var msg = form.getAttribute("data-confirm");
        form.removeAttribute("data-confirm");
        form.submit();
        if (msg) form.setAttribute("data-confirm", msg);
      };
      openModal(readConfirmOptions(form));
    },
    true
  );

  document.addEventListener("click", function (e) {
    var btn = e.target.closest("button[data-confirm], input[type='submit'][data-confirm]");
    if (!btn) return;
    var form = btn.form;
    if (!form) return;
    e.preventDefault();
      pendingAction = function () {
        var action = btn.getAttribute("formaction");
        var method = btn.getAttribute("formmethod");
        if (action) form.setAttribute("action", action);
        if (method) form.setAttribute("method", method);
        form.submit();
      };
    openModal(readConfirmOptions(btn));
  });
})();
