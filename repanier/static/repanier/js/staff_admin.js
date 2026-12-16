// Staff admin form: checking "Repanier administrator" also checks the
// "order manager" and "invoice manager" roles, mirroring the
// implication applied server-side in UserDataForm.clean().
document.addEventListener("DOMContentLoaded", function () {
  var admin = document.getElementById("id_is_repanier_admin");
  if (!admin) return;
  var sync = function () {
    if (!admin.checked) return;
    ["id_is_order_manager", "id_is_invoice_manager"].forEach(function (id) {
      var el = document.getElementById(id);
      if (el && !el.checked) el.checked = true;
    });
  };
  admin.addEventListener("change", sync);
});
