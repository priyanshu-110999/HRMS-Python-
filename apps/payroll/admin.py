from django.contrib import admin
from .models import (
    Allowance,
    ArrearsRecovery,
    Contract,
    Deduction,
    FilingStatus,
    LoanAdvance,
    PayrollBatch,
    Payslip,
    PayslipAutoGeneration,
    Reimbursement,
    SalaryStructure,
)

admin.site.register([
    FilingStatus,
    Allowance,
    Deduction,
    SalaryStructure,
    Contract,
    PayrollBatch,
    Payslip,
    LoanAdvance,
    Reimbursement,
    ArrearsRecovery,
    PayslipAutoGeneration,
])
