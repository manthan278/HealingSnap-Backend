import { formatTimestamp, formatNumber } from "./helper.js";


let table = null
let startDate = null
let endDate = null
let doctor_id = null
let patient_id = null
let status = null
let userType = null
let payment_info = null


function initializeReportsTable() {
    startDate = $('#startDate').val();
    endDate = $('#endDate').val();
    doctor_id = $('#doctors').val();
    patient_id = $('#patients').val();
    status = $('#payment_status').val();

    if (status && !patient_id.length > 0 && !doctor_id.length > 0){
        alert("Please select doctor.");
        return;
    }

    if ((startDate && !endDate) || (!startDate && endDate)) {
        alert("Please select both Start Date and End Date.");
        return;
    }

    if (startDate && endDate && new Date(startDate) > new Date(endDate)) {
        alert("Start Date cannot be greater than End Date.");
        return;
    }
    
    if (startDate && endDate &&  !doctor_id.length > 0 &&  !patient_id.length > 0) {
        alert("Please select either doctor or patient.");
        return;
    }

    $(".onLoadMessage").addClass('d-none');
    $(".data-table").removeClass('d-none');

    if ($.fn.DataTable.isDataTable('#reports-data')) {
        table.destroy();
        $('#reports-data').empty();
    }
    
    if(patient_id.length > 0 && !doctor_id.length > 0){
        userType = "patient"
    }
    else{
        userType = "doctor"

    }


    $.ajax({
        url: `/admin/reports/columns?user_type=${userType}`,  
        type: 'GET',
        beforeSend: function(xhr) {
            xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
        },
        success: function(response) {
            if (response.status === 401) {
                window.location.href = "/admin/login";
            }    
            let columns = response.columns.map(col => ({
                data: col.data, 
                title: col.title,
                render: function(data, type, row) {
                    if (col.data === 'status' && userType === 'doctor') {
                        return data === "Credit"
                            ? `<span class="badge badge-pill badge-success">Credit</span>`
                            : `<span class="badge badge-pill badge-danger">Debit</span>`;
                    }
                    else if (col.data === 'is_credit' && userType === 'patient'){
                        return data === false
                            ? `<span class="badge badge-pill badge-warning">Refunded</span>`
                            : `<span class="badge badge-pill badge-danger">Debit</span>`;
                    }

                    if (col.data === 'paid_to_doctor' && userType === 'doctor') {
                        if (row.status === 'Credit') {  
                            if (data === true) {
                                return `<span class="badge badge-pill badge-success">Paid</span>`;
                            } else if (row.paid_to_doctor === null ) {
                                return `<span class="badge badge-pill badge-warning">Refunded</span>`;
                            } else {
                                return `<span class="badge badge-pill badge-danger">Pending</span>`;
                            }
                        } else {
                            return `<span class="badge badge-pill badge-secondary">N/A</span>`;
                        }
                    }
                    if (col.data === 'wallet' && userType === 'patient') {
                        if (row.wallet) {  
                            return `${row.wallet.amount || 0}`
                                
                        }  
                    }

                    
                    if (col.data === 'subscription_plan' && userType === 'patient'){
                        if (row.subscription_plan){
                            return row.subscription_plan?.item?.name || 'N/A'
                        }
                    }

                    return data !== undefined && data !== null ? data : 'N/A';  

                }
            }));

            table = $('#reports-data').DataTable({
                processing: true,
                serverSide: true,
                ajax: {
                    url: '/admin/reports',
                    type: 'POST',
                    data: function (d) {
                        d.page = (d.start / d.length) + 1;
                        d.per_page = d.length;
                        d.start_date = startDate;
                        d.end_date = endDate;
                        d.doctor_id = doctor_id && doctor_id.length > 0 ? doctor_id.join(',') : '';
                        d.patient_id = patient_id && patient_id.length > 0 ? patient_id.join(',') : '';
                        d.status = status;
                    }
                },
                drawCallback: function(response) {
                    let data = response.json;
                    let consultationFeeIndex = -1;
                    let amountIndex = -1;

                    $('#reports-data thead th').each(function(index) {
                        const headerText = $(this).text().trim().toLowerCase();
                        if (headerText === 'consultation fee') {
                            consultationFeeIndex = index;
                        }
                        if (headerText === 'total amount') {
                            amountIndex = index;
                        }
                    });

                    $('#reports-data tbody tr').each(function () {
                        const cells = $(this).find('td');
                        if (consultationFeeIndex !== -1) {
                            let fee = cells.eq(consultationFeeIndex).text().trim();
                            if ($.isNumeric(fee)) {
                                cells.eq(consultationFeeIndex).text(parseFloat(fee).toLocaleString('en-IN'));
                            }
                        }
                        if (amountIndex !== -1) {
                            let amount = cells.eq(amountIndex).text().trim();
                            if ($.isNumeric(amount)) {
                                cells.eq(amountIndex).text(parseFloat(amount).toLocaleString('en-IN'));
                            }
                        }
                    });

                    if (data.payments_info_patient && Object.keys(data.payments_info_patient).length !== 0) {
                        payment_info = data.payments_info_patient;
                        $('.patients-info .totalPaid, .patients-info .walletUsed').html(0)
                        setPatientPaymentInfo(payment_info);
                    }
                    else if(data.payments_info_doctor && Object.keys(data.payments_info_doctor).length !== 0){
                        payment_info = data.payments_info_doctor;
                        $('.doctors-info .totalReceived, .doctors-info .totalPaid, .doctors-info .totalEarnings .doctors-info .amountPay').html(0)
                        setDoctorPaymentInfo(payment_info);
                    }
                    else{
                        $('.patients-info .totalPaid, .patients-info .walletUsed').html(0)

                        $('.doctors-info .totalReceived, .doctors-info .totalPaid, .doctors-info .totalEarnings, .doctors-info .amountPay').html(0)

                    }
                    
                    if (data?.data.length > 0){
                        $("#export-excel").removeClass('d-none')
                    }
                    else{
                        $("#export-excel").addClass('d-none')
                    }
                    console.log(data?.data, "===")
                    if (data?.pay_dues){
                        $("#pay-dues").removeClass('d-none')
                    }
                    else{
                        $("#pay-dues").addClass('d-none')
                    }
                },
                columns: columns, 
                ordering: false,
                language: {
                    emptyTable: "No Transactions Available"
                }
            });
        },
        error: function(xhr) {
            if (xhr.status === 401) {
                window.location.href = "/admin/login";
            } else {
                alert("Something went wrong");
            }
        }
    });
}

function setPatientPaymentInfo(data){
    $('.doctors-info').addClass('d-none')
    $('.patients-info').removeClass('d-none')
    $('.patients-info').find('.totalPaid').html(formatNumber(data.total_payments_amount));
    $('.patients-info').find('.walletUsed').html(formatNumber(data.total_wallet_used));
}

function setDoctorPaymentInfo(data){
    $('.patients-info').addClass('d-none')
    $('.doctors-info').removeClass('d-none')
    $('.doctors-info').find('.totalReceived').html(formatNumber(data.total_payments));
    $('.doctors-info').find('.totalPaid').html(formatNumber(data.total_paid));
    $('.doctors-info').find('.totalEarnings').html(formatNumber(data.total_earnings));
    $('.doctors-info').find('.amountPay').html(formatNumber(data.total_consultation_fee));

}


$(document).ready(function () {

    $('#generateReportBtn, #resetFiltersBtn').prop('disabled', true);

    function checkFilters() {
        let startDate = $('#startDate').val();
        let endDate = $('#endDate').val();
        let doctor = $('#doctors').val();
        let patient = $('#patients').val();
        let paymentStatus = $('#payment_status').val();
        
        if (startDate || endDate || doctor.length > 0 || patient.length > 0 || paymentStatus) {
            $('#generateReportBtn, #resetFiltersBtn').prop('disabled', false);
            
        } 
        else {
            $('#generateReportBtn, #resetFiltersBtn').prop('disabled', true);
            
            $("#export-excel").addClass('d-none')

        }
    }
 
    $('#startDate, #endDate, #doctors, #patients, #payment_status').on('change keyup', checkFilters);

    $('#generateReportBtn').on('click', function (e) {
        e.preventDefault();
        
        initializeReportsTable();
    });

    $('#resetFiltersBtn').on('click', function () {
        $(".data-table").addClass('d-none');
        $(".onLoadMessage").removeClass('d-none');
        $('#startDate, #endDate, #doctors, #patients, #payment_status').val('');
        $('#doctors, #patients').val([]).trigger('change');
        $('.patients-info .totalPaid, .patients-info .walletUsed').html(0)
        $('.doctors-info .totalReceived, .doctors-info .totalPaid, .doctors-info .totalEarnings, .doctors-info .amountPay' ).html(0)
        
        if ($.fn.DataTable.isDataTable('#reports-data')) {
            table.destroy();
            $('#reports-data').empty();
        }
        checkFilters();
    });

    $('#pay-dues').on('click', function () {
        const doctorId = $('#doctors').val();   
        const doctorName = $('#doctors option:selected').text();  

        if (!doctorId) {
            alert('Please select a doctor to pay dues for.');
            return;
        }

        if (!confirm(`Are you sure you want to settle the previous dues of ${doctorName.trim()}?`)) {
            return;
        }
        showLoader();

        $.ajax({
            url: `/admin/doctors/${doctorId}/pay-dues`,
            type: 'POST',
            contentType: 'application/json',
            success: function (response) {
                hideLoader();

                initializeReportsTable();
            },
            error: function (xhr) {
                hideLoader();

                let errorMsg = 'Something went wrong!';
                if (xhr.responseJSON && xhr.responseJSON.detail) {
                    errorMsg = xhr.responseJSON.detail;
                }
                alert(`Error: ${errorMsg}`);
            }
        });
    });

    function showLoader() {
        const spinner = `
            <div id="global-loader" style="
                position: fixed; 
                top: 0; left: 0; 
                width: 100%; height: 100%; 
                background: rgba(255,255,255,0.7); 
                display: flex; 
                justify-content: center; 
                align-items: center; 
                z-index: 9999;">
                <div class="spinner-border text-primary" role="status">
                    <span class="sr-only">Loading...</span>
                </div>
            </div>
        `;
        $('body').append(spinner);
    }

    function hideLoader() {
        $('#global-loader').remove();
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
        checkFilters();

      });
    }

    updateSelectionText('#doctors');
    updateSelectionText('#patients');

    $('#export-excel').on('click', function () {
        let doctorId = $('#doctors').val();
        let patientId = $('#patients').val();
        const doctorName = $('#doctors option:selected').text();
        const patientName = $('#patients option:selected').text();
        const startDate = $('#startDate').val();
        const endDate = $('#endDate').val();
        const status = $('#payment_status').val()
        doctor_id = doctorId && doctorId.length > 0 ? doctorId?.join(',') : '';
        patient_id = patientId && patientId.length > 0 ? patientId?.join(',') : '';
        let fileName = '';

                  
    
        if (status && !patientId.length > 0 && !doctor_id.length > 0){
            alert("Please select doctor.");
            return;
        }
    
        if ((startDate && !endDate) || (!startDate && endDate)) {
            alert("Please select both Start Date and End Date.");
            return;
        }
    
        if (startDate && endDate && new Date(startDate) > new Date(endDate)) {
            alert("Start Date cannot be greater than End Date.");
            return;
        }
        
        if (startDate && endDate &&  !doctor_id.length > 0 &&  !patient_id.length > 0) {
            alert("Please select either doctor or patient.");
            return;
        }
    
        // Build URL
        let url = `/admin/export-excel?`;
        if (doctor_id) url += `doctor_id=${encodeURIComponent(doctor_id)}&`;
        if (patient_id) url += `patient_id=${encodeURIComponent(patient_id)}&`;
        if (startDate) url += `start_date=${encodeURIComponent(startDate)}&`;
        if (endDate) url += `end_date=${encodeURIComponent(endDate)}&`;
        if (status) url += `status=${encodeURIComponent(status)}&`;
    
        url = url.replace(/&$/, '');
    
        const link = document.createElement('a');
        link.href = url;
        link.download = fileName;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
    });

    $("#doctors").next('.select2').find('.select2-selection__rendered').text('Select');
    $("#patients").next('.select2').find('.select2-selection__rendered').text('Select');
    
})    
