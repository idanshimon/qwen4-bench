# Each mutant = (name, old, new) applied to money.py. A good test suite fails on each.
MUTANTS = [
  ("parse_frac_pad", 'ljust(2, "0")', 'rjust(2, "0")'),
  ("parse_sign", "-cents if sign else cents", "cents"),
  ("add_currency", 'if self.currency != other.currency:', 'if False:'),
  ("alloc_rem_order", "parts[i % len(parts)] += 1", "parts[-1 - (i % len(parts))] += 1"),
  ("alloc_neg_ratio", " or any(r < 0 for r in ratios)", ""),
  ("str_pad", "{c % 100:02d}", "{c % 100}"),
  ("str_neg", 'sign = "-" if self.cents < 0 else ""', 'sign = ""'),
  ("parse_3dec", r"(\d{1,2})", r"(\d{1,3})"),
  ("alloc_floor", "self.cents * r // total", "round(self.cents * r / total)"),
]
