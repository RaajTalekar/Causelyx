from .fines import has_unpaid_fines


class Member:
    LOAN_LIMIT = 3

    def __init__(self, name):
        self.name = name
        self.loans = []              # list of isbn
        self.fees = []               # outstanding fees

    def can_borrow(self):
        """Below the loan limit and not blocked by unpaid fines."""
        return len(self.loans) < self.LOAN_LIMIT and not has_unpaid_fines(self.fees)

    def add_loan(self, isbn):
        self.loans.append(isbn)

    def remove_loan(self, isbn):
        if isbn in self.loans:
            self.loans.remove(isbn)

    def add_fee(self, amount):
        if amount > 0:
            self.fees.append(amount)

    def pay_all(self):
        """Clear all fees and return the amount paid."""
        paid = sum(self.fees)
        self.fees = []
        return paid
