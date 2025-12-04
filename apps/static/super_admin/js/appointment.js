$(document).ready(function () {
    initializeAppointmentTable();
    
   
    $('form').on('submit', function (e) {
        e.preventDefault();
        table.ajax.reload()  
    });

    $('.clear-filter-btn').on('click', function () {
        $('form')[0].reset(); 

        $('#doctor-select').val(null).trigger('change');
        $('#patient-select').val(null).trigger('change'); 
        $('#appointmentStatus').val(null).trigger('change'); 

        table.ajax.reload();
    });
    
});

let table = null;

function initializeAppointmentTable() {
    if (table) {
        table.destroy();
        $('#appointmentsTable').empty();
    }

    table = $('#appointmentsTable').DataTable({
        processing: true,
        serverSide: true,
        ajax: {
            url: '/admin/appointment-history',
            type: 'GET',
            beforeSend: function(xhr) {
                xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest'); 
            }, 
            data: d => {
                const doctor = $('#doctor-select').val();  
                const patient = $('#patient-select').val();
                const status = $('#appointmentStatus').val();

                d.doctor = doctor && doctor.length > 0 ? doctor.join(',') : ''; 
                d.patient = patient && patient.length > 0 ? patient.join(',') : '';
                d.status = status && status.length > 0 ? status.join(',') : '';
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
            let data = response.json;

            let doctorSelect = $('#doctor-select');
            let patientSelect = $('#patient-select');
            let appointmentStatus = $('#appointmentStatus')
            
            doctorSelect.empty();
            patientSelect.empty();
            appointmentStatus.empty();

            if (data.doctors && data.doctors.length > 0) {
                doctorSelect.append(`<option value="">Select</option>`);

                data.doctors.forEach(doctor => {
                    doctorSelect.append(`<option value="${doctor.id}">${doctor.full_name}</option>`);
                });
            }

            if (data.patients && data.patients.length > 0) {
                patientSelect.append(`<option value="">Select</option>`);

                data.patients.forEach(patient => {
                    patientSelect.append(`<option value="${patient.id}">${patient.full_name}</option>`);
                });
            }
            if (data.appointment_statuses && data.appointment_statuses.length > 0) {
                data.appointment_statuses.forEach(status => {
                    appointmentStatus.append(`<option value="${status}">${status}</option>`);
                });
            }


            
            

            doctorSelect.select2({minimumInputLength: 0});
            patientSelect.select2({minimumInputLength: 0, width: '100%'});
            appointmentStatus.select2({minimumInputLength: 0, width: '100%'});
            
            $("#doctor-select").next('.select2').find('.select2-selection__rendered').text('Select');
            $("#patient-select").next('.select2').find('.select2-selection__rendered').text('Select');
            $("#appointmentStatus").next('.select2').find('.select2-selection__rendered').text('Select');
            
            updateSelectionText('#doctor-select');
            updateSelectionText('#patient-select');
            updateSelectionText('#appointmentStatus');

            if (data.selected_doctors) {
                console.log(data.selected_doctors.length)
                var selectionText = data.selected_doctors.length > 0 ? data.selected_doctors.length + ' selected' : 'Select';
                console.log(selectionText);
                
                doctorSelect.next('.select2').find('.select2-selection__rendered').text(selectionText);
          
                doctorSelect.val(data.selected_doctors).trigger('change');
            }
            if (data.selected_patients) {
                patientSelect.val(data.selected_patients).trigger('change');
            }
            
            if (data.selected_status) {
                appointmentStatus.val(data.selected_status).trigger('change');
            }
        },
        columns: [
            { data: "doctor_name", title: "Doctor Name"},
            { data: "patient_name", title: "Patient Name" },
            { data: "appointment_date", title: "Appointment Date" },
            {
                data: "status", 
                title: "Status", 
                orderable: true,
                render: (data, type, row) => {
                    let statusClass, statusText;
                    switch (row.status) {
                        case "pending":
                            statusClass = 'warning';
                            statusText = 'Pending';
                            break;
                        case "confirmed":
                            statusClass = 'primary';
                            statusText = 'Confirmed';
                            break;
                        case "refunded":
                            statusClass = 'danger';
                            statusText = 'Refunded';
                            break;
                        case "completed":
                            statusClass = 'success';
                            statusText = 'Completed';
                            break;
                        case "ongoing":
                            statusClass = 'info';
                            statusText = 'Ongoing';
                            break;
                        default:
                            statusClass = 'light';
                            statusText = 'Unknown';
                    }
                    return `<span class="badge badge-${statusClass} p-1">${statusText}</span>`;
                }
            },
            {
                data: "payment_status", 
                title: "Payment Status", 
                orderable: true,
                render: (data, type, row) => {
                    let statusClass, statusText;
                    switch (row.payment_status) {
                        case "pending":
                            statusClass = 'warning';
                            statusText = 'Pending';
                            break;
                        case "completed":
                            statusClass = 'success';
                            statusText = 'Completed';
                            break;
                        case "failed":
                            statusClass = 'danger';
                            statusText = 'Failed';
                            break;
                        case "cancelled":
                            statusClass = 'dark';
                            statusText = 'Cancelled';
                            break;
                        case "expired":
                            statusClass = 'secondary';
                            statusText = 'Expired';
                            break;
                        case "refunded":
                            statusClass = 'danger';
                            statusText = 'Refunded';
                            break;
                        default:
                            statusClass = 'light';
                            statusText = 'Unknown';
                    }
                    return `<span class="badge badge-${statusClass} p-1">${statusText}</span>`;
                }
            },  
                    
            { data: "actions", title: "Actions", render: function (data, type, row) {
                let buttons = '';
                              
                
                buttons += `<a href="/admin/appointment/${row.id}" title="View details" class="btn btn-info btn-circle btn-sm">
                                <i class="fa fa-eye"></i>
                            </a>`
                               

                return buttons;
            }}
        ],
        ordering: false,
        language: {
            emptyTable: "No Appointments"
        }
    });
}


function updateSelectionText(selector) {
    $(selector).on('change', function() {
      var selectedValues = $(this).val();
      
      if (selectedValues.includes("")) {
        $(this).val([])

      }
      
      var selectedCount = $(this).val() && $(this).val().length > 0 ? $(this).val().length : 0;
      var selectionText = selectedCount > 0 ? selectedCount + ' selected' : 'Select';
      $(this).next('.select2').find('.select2-selection__rendered').text(selectionText);

    });
  }



  

