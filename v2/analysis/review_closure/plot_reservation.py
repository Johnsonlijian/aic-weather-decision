"""Draw the archived forecast update and paired reservation comparisons in Figure 7."""
import argparse
from pathlib import Path
import sys

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data',type=Path,required=True);ap.add_argument('--out',type=Path,required=True)
    args=ap.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "illustrations/scripts"))
    from journal_figures import reservations
    reservations(args.data, args.out)

if __name__ == "__main__":
    main()
