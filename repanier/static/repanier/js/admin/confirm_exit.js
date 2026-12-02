(function ($) {
    $(document).ready(function () {
        if (location.pathname.indexOf("change") > -1) {
            return;
        }
        var $form = $("#changelist-form");
        if (!$form.length) {
            $form = $("form").first();
        }
        if (!$form.length) {
            return;
        }

        var fields = [];
        $form.find("input, select, textarea").each(function () {
            if (this.type === "hidden" || this.disabled) {
                return;
            }
            if (this.type === "checkbox" || this.type === "radio") {
                $(this).data("initialValue", this.checked);
            } else {
                $(this).data("initialValue", $(this).val());
            }
            fields.push(this);
        });

        function isDirty() {
            for (var i = 0; i < fields.length; i++) {
                var el = fields[i];
                if (el.disabled) {
                    continue;
                }
                if (el.type === "checkbox" || el.type === "radio") {
                    if (el.checked !== $(el).data("initialValue")) {
                        return true;
                    }
                } else if ($(el).val() !== $(el).data("initialValue")) {
                    return true;
                }
            }
            return false;
        }

        $form.on("submit", function () {
            fields = [];
        });

        window.addEventListener("beforeunload", function (e) {
            if (!isDirty()) {
                return;
            }
            var message = gettext("New information not saved. Do you wish to leave the page?");
            e.preventDefault();
            e.returnValue = message;
            return message;
        });
    });
})(django.jQuery);
