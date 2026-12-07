"""Integer-cent trading fee policy shared by spot and historical replay."""


def total_cents(price, units):
    return (price * units + 500) // 1000


def execution_fee(total, basis_points):
    return (total * basis_points + 5000) // 10000


def affordable_shares(cash, price, basis_points):
    low, high = 0, cash // price
    while low < high:
        midpoint = (low + high + 1) // 2
        total = midpoint * price
        if total + execution_fee(total, basis_points) <= cash:
            low = midpoint
        else:
            high = midpoint - 1
    return low
