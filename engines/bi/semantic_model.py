import networkx as nx
import pandas as pd


def validate_relationship(
    from_df: pd.DataFrame,
    from_col: str,
    to_df: pd.DataFrame,
    to_col: str,
    cardinality: str = "many_to_one",
    existing_edges: list[tuple[str, str]] | None = None,
    from_id: str = "from",
    to_id: str = "to",
) -> dict:
    """
    Validate relationship cardinality, duplicate keys, orphan records, and path ambiguity.
    """
    if from_col not in from_df.columns:
        return {"valid": False, "error": f"Column '{from_col}' not found in source table."}
    if to_col not in to_df.columns:
        return {"valid": False, "error": f"Column '{to_col}' not found in target table."}

    from_vals = from_df[from_col].dropna()
    to_vals = to_df[to_col].dropna()

    from_dups = int(from_vals.duplicated().sum())
    to_dups = int(to_vals.duplicated().sum())

    if cardinality == "many_to_one" and to_dups > 0:
        return {
            "valid": False,
            "error": f"Target key '{to_col}' has {to_dups} duplicate(s); cannot form Many-to-One.",
            "duplicate_keys_target": to_dups,
        }
    if cardinality == "one_to_many" and from_dups > 0:
        return {
            "valid": False,
            "error": f"Source key '{from_col}' has {from_dups} duplicate(s); cannot form One-to-Many.",
            "duplicate_keys_source": from_dups,
        }
    if cardinality == "one_to_one" and (from_dups > 0 or to_dups > 0):
        return {
            "valid": False,
            "error": "One-to-One requires unique keys on both sides.",
            "duplicate_keys_source": from_dups,
            "duplicate_keys_target": to_dups,
        }

    # Check ambiguous / cyclic paths
    G = nx.Graph()
    for u, v in (existing_edges or []):
        G.add_edge(u, v)
    if G.has_node(from_id) and G.has_node(to_id) and nx.has_path(G, from_id, to_id):
        return {
            "valid": False,
            "error": "Adding this relationship creates an ambiguous/cyclic path between tables.",
        }

    # Orphan records check
    if cardinality in {"many_to_one", "one_to_one"}:
        orphans = int((~from_vals.isin(set(to_vals))).sum())
    else:
        orphans = int((~to_vals.isin(set(from_vals))).sum())

    return {
        "valid": True,
        "cardinality": cardinality,
        "duplicate_keys_source": from_dups,
        "duplicate_keys_target": to_dups,
        "orphan_records": orphans,
    }


def build_validated_join(
    fact_df: pd.DataFrame,
    dim_df: pd.DataFrame,
    fact_col: str,
    dim_col: str,
    cardinality: str = "many_to_one",
) -> pd.DataFrame:
    """
    Join fact and dimension tables safely, preventing double counting by deduplicating
    the dimension key on the 'one' side if necessary.
    """
    if cardinality == "many_to_one":
        dim_clean = dim_df.drop_duplicates(subset=[dim_col])
        return fact_df.merge(
            dim_clean, left_on=fact_col, right_on=dim_col, how="left", suffixes=("", "_dim")
        )
    if cardinality == "one_to_one":
        fact_clean = fact_df.drop_duplicates(subset=[fact_col])
        dim_clean = dim_df.drop_duplicates(subset=[dim_col])
        return fact_clean.merge(
            dim_clean, left_on=fact_col, right_on=dim_col, how="inner", suffixes=("", "_dim")
        )
    raise ValueError("Unsupported join cardinality for direct aggregation; use a bridge table.")
