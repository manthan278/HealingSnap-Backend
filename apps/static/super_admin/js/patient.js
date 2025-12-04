$(document).ready(function () {
    initializePatientTable();
    
});

let table = null;
var actionType = ""; 



function initializePatientTable() {
    if (table) {
        table.destroy();
        $('#patientsTable').empty();
    }

    table = $('#patientsTable').DataTable({
        processing: true,
        serverSide: true,
        ajax: {
            url: '/admin/patient-management',
            type: 'GET',
            beforeSend: function(xhr) {
                xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest'); 
            },
            data: d => {
                d.page = (d.start / d.length) + 1;
                d.per_page = d.length;
            },
            error: function(xhr, error, thrown) {
                console.log("AJAX error triggered", xhr.status);

                if (xhr.status === 401) {
                    window.location.href = "/admin/login";
                } 
                else {
                    alert("Something went wrong: " + thrown);
                }
            }
        },
        drawCallback: function(response) {
            if (response && response.detail === "Unauthorized") {
                window.location.href = "/admin/login";
            }
        },  
        columns: [
            { data: "name", title: "Name"},
            { data: "email", title: "Email" },
            { data: "number", title: "Phone Number" },
            { data: "status", title: "Status", 
                orderable: true,
                render: (data, type, row) => {
                    const statusClass = row.status ? 'success' : 'danger';
                    const statusText = row.status ? 'Active' : 'Inactive';
                    return `<span class="badge badge-pill badge-${statusClass}">${statusText}</span>`;
                } },
                      
            { data: "actions", title: "Actions", render: function (data, type, row) {
                let buttons = '';

                if (!row.status) {
                    buttons += `<a href="#" data-toggle="modal" title="Active profile" 
                                class="btn btn-success btn-circle btn-sm approveButton disapprove_warper_${row.profile_id} m-1" 
                                data-profile-id="${row.profile_id}" id="approveButton">
                                <i class="fas fa-check"></i></a>`;
                }

                buttons += `<a href="/admin/patient-profile/${row.id}" title="View profile" 
                            class="btn btn-info btn-circle btn-sm edit_profile_button_${row.id} m-1">
                            <i class="fa fa-eye"></i></a>`;

                if (row.status) {
                    buttons += `<a href="#" data-toggle="modal" title="Inactive profile" 
                                class="btn btn-danger btn-circle btn-sm disapproveButton disapprove_warper_${row.profile_id} m-1" 
                                data-profile-id="${row.profile_id}" id="disapproveButton">
                                <i class="fa fa-times-circle"></i></a>`;
                }

                return buttons;
            }}
        ],
        ordering: false,
        language: {
            emptyTable: "No Patients"
        }
    });
}

$(document).on('click', '.approveButton', function () {
    $('#PatientConfirmModal').modal('show');
    actionType = "approve";
    action = "Approved";
    action_badge = `<span class="badge badge-success p-1">Active</span>`
    profileId = $(this).data('profile-id');
    $('#patient_confirm_modal').text("Confirm Profile");
    $('#modal-body-content').html("Are you sure you want to activate this profile?");
    $('#confirmAction').removeClass('btn-danger').addClass('btn-success').text('Activate');
});

$(document).on('click', '.disapproveButton', function () {
    $('#PatientConfirmModal').modal('show');
    actionType = "disapprove";
    action = "Rejected";
    action_badge =`<span class="badge badge-danger p-1">Inactive</span>`
    profileId = $(this).data('profile-id');
    $('#patient_confirm_modal').text("Confirm Profile");
    $('#modal-body-content').html("Are you sure you want to Deactivate this profile?");
    $('#confirmAction').removeClass('btn-success').addClass('btn-danger').text('Deactivate');
});

$('#confirmAction').on('click', function () {
    if (actionType === "" & profileId == "") {
        return; 
    }
    var formData = new FormData();
    formData.append('action', actionType);
    formData.append('profile_id', profileId);
    tag = '<div class="spinner-border text-light"></div>';
    $("#confirmAction").html(tag);
    $("#pageOverlay").removeClass('d-none');
    $.ajax({
        url: '/admin/update-patient-verification',
        type: 'POST',
        data: formData,
        contentType: false,
        processData: false,
        success: function (response) {
            $(".spinner-border").remove();
            if (response.success) {
                $(".status_change_wraper_"+profileId).html(action_badge);
                $(".disapprove_warper_"+profileId).remove();
                $('#PatientConfirmModal').modal('hide');
                $('.modal-backdrop').remove();
                table.ajax.reload(null, false)

            }
            $('#PatientConfirmModal').modal('hide');
        },
        error: function (xhr, status, error) {
            alert("An error occurred: " + error);
            $('#PatientConfirmModal').modal('hide');
        }
    });
});