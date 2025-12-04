$(document).ready(function () {
    initializeDisputeTable();
    initializeUserForm();
    setupEventListeners();
});

let table = null;
let userForm = null;
let action = null;
const spinner = '<div class="spinner-border text-light"></div>';
let formMethod = null;
let formUrl = null;

function capitalizeFirstLetter(str) {
    return str.charAt(0).toUpperCase() + str.slice(1);
}


function initializeDisputeTable() {
    if (table) {
        table.destroy();
        $('#userDatatable').empty();
    }

    table = $('#userDatatable').DataTable({
        processing: true,
        serverSide: true,
        ajax: {
            url: '/admin/users',
            type: 'GET',
            data: d => {
                d.page = (d.start / d.length) + 1;
                d.per_page = d.length;
            }
        },
        columns: [
            { data: 'full_name' },
            { data: 'email' },
            { data: 'phone_number' },
            {
                data: 'role',
                render: (data, type, row) => {
                    const roleClass = row.role === 'support_admin' ? 'primary' : 'info';
                    const roleText = row.role === 'support_admin' ? 'Support' : 'Finance';
                    return `<span class="badge badge-pill badge-${roleClass}">${roleText}</span>`;
                }
            },
            {
                data: 'is_active',
                orderable: false,
                searchable: false,
                render: (data, type, row) => {
                    const statusClass = row.is_active ? 'success' : 'danger';
                    const statusText = row.is_active ? 'Active' : 'Inactive';
                    return `<span class="badge badge-pill badge-${statusClass}">${statusText}</span>`;
                }
            },
            {
                data: 'actions',
                orderable: false,
                searchable: false,
                render: (data, type, row) => `
                    <button type="button" class="btn btn-circle btn-sm btn-info editUser" title="Edit" data-toggle="modal" data-target="#userModal" data-id="${row.user_id}">
                        <i class="fas fa-edit"></i>
                    </button>
                `
            }
        ],
        ordering: false,
        language: {
            emptyTable: "No Users"
        }
    });
}



function initializeUserForm() {
    userForm = $("#userDetails").validate({
        rules: {
            full_name: { required: true },
            email: { required: true, email: true },
            password: { required: true, minlength: 6 },
            confirm_password: { required: true, equalTo: "#password", minlength: 6 },
            mobile_number: { required: true, maxlength: 10, minlength: 10, number: true },
            role: { required: true },
            is_active: { required: true }
        },
        messages: {
            confirm_password: { equalTo: "Please enter your password again." },
        },
        errorElement: "small",
        errorClass: "text-danger",
        submitHandler: (form, event) => {
            event.preventDefault();
            const formData = $("#userDetails").serializeArray().reduce((acc, field) => {
                acc[field.name] = field.value;
                return acc;
            }, {});
            const jsonFormData = JSON.stringify(formData);
            $("#formSubmit").html(spinner).attr("disabled", true);
            $("#serverError").removeClass("text-success")
            $("#serverError").removeClass("text-danger")
            $.ajax({
                url: formUrl,
                type: formMethod,
                data: jsonFormData,
                contentType: 'application/json',
                success: response => {
                    const messageClass = response.success ? 'text-success' : 'text-danger';
                    $("#serverError").addClass(messageClass).text(response.message);
                    $("#formSubmit").html(capitalizeFirstLetter(action)).attr("disabled", false);
                    if(response.success) {
                    setTimeout(() => {
                        $("#userModal").modal('hide');
                        table.ajax.reload(null, false);
                    }, 1000);
                    }
                }
            });
        }
    });

}

// Reset form validation on modal close to remove error messages and classes from previous form submission attempt
$('#userModal').on('hidden.bs.modal', function (e) {
    userForm.resetForm();
    $(".error").removeClass("error");
    $(".form-control").removeClass("is-invalid");
    $(".form-control").removeClass("text-danger");
    $("#serverError").text("");
    $("#formSubmit").text(capitalizeFirstLetter(action));
    $("#formSubmit").attr("disabled", false);
    $("#serverError").removeClass("text-success")
    $("#serverError").removeClass("text-danger")
});

function fillFormMetadata(details = {}) {
    const isCreateAction = action === "create";
    $("#userModalLabel").text(isCreateAction ? "Create a user" : "Update user");
    $("#formSubmit").text(isCreateAction ? "Create" : "Update");
    $("#password").rules("add", { required: isCreateAction });
    $("#confirm_password").rules("add", { required: isCreateAction });

    if (details) {
        $("#fullName").val(details.full_name);
        $("#email").val(details.email);
        $("#mobileNumber").val(details.phone_number);
        $("#userStatus").val(details.is_active ? "active" : "inactive").change();
        $("#userRole").val(details.role === "support_admin" ? "support_admin" : "emp_admin").change();
    }
}

function setupEventListeners() {
    $(".createUser").on("click", () => {
        $("#serverError").text("");
        formMethod = "POST";
        formUrl = "/admin/users/create/";
        action = "create";
        fillFormMetadata();
        $("#userDetails")[0].reset();
        userForm.resetForm();
        $(".error").removeClass("error");
        $(".form-control").removeClass("is-invalid");
    });

    $("#formSubmit").on("click", () => {
        $("#serverError").text("");
        $("#userDetails").submit();
    });

    $(document).on('click', '.editUser', function () {
        $("#serverError").text("");
        formMethod = "PATCH";
        action = "update";
        const userId = $(this).data('id');
        formUrl = `/admin/users/update/${userId}`;
        $("#userDetails")[0].reset();
        userForm.resetForm();
        $.ajax({
            url: `/admin/users/${userId}`,
            type: "GET",
            success: response => {
                if (response.success) {
                    $(".error").removeClass("error");
                    $(".form-control").removeClass("is-invalid");
                    fillFormMetadata(response.data);
                }
            }
        });
    });
}