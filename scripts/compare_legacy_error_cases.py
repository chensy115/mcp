"""Compare validation and error responses with the verified legacy source."""

from scripts.compare_legacy_real_data import CURRENT_FUNCTIONS, load_legacy


def main() -> None:
    legacy = load_legacy(
        {
            "SALES_FILE": "/storage/sales_data.xlsx",
            "CURRENT_SALES_FILE": "/storage/sales.xlsx",
            "INVENTORY_FILE": "/storage/inventory.xlsx",
            "INVENTORY_VALUE_FILE": "/storage/inventory_value.xlsx",
            "FINANCE_DB_FILE": "/finance/finance_profit.db",
        }
    )
    cases = [
        ("get_sales_history", ("",), {}),
        ("get_sales_history", ("B000000000",), {"start_month": "bad"}),
        ("get_current_sales", ("",), {}),
        ("get_inventory", ("",), {}),
        ("search_product", ("",), {}),
        ("get_inventory_value", ("",), {}),
        ("get_finance_history", ("",), {}),
        ("get_sales_ranking", (), {"metric": "unsupported"}),
        ("get_inventory_ranking", (), {"metric": "unsupported"}),
        ("get_replenishment_forecast", ("",), {}),
        ("get_parent_children", ("",), {}),
        ("get_product_batch", ([],), {}),
        ("get_product_batch", (["B000000000"],), {"datasets": ["bad"]}),
        ("filter_products", ("今日销量", "bad", 0), {}),
        ("filter_products", ("unsupported", "gte", 0), {}),
    ]

    mismatches = []
    for name, positional, keywords in cases:
        legacy_result = legacy[name](*positional, **keywords)
        current_result = CURRENT_FUNCTIONS[name](*positional, **keywords)
        if legacy_result != current_result:
            mismatches.append(name)
            print(f"MISMATCH {name}")
        else:
            print(f"MATCH    {name}")

    if mismatches:
        raise SystemExit(f"Error-response comparison failed: {mismatches}")
    print(f"All {len(cases)} validation/error comparisons matched")


if __name__ == "__main__":
    main()
