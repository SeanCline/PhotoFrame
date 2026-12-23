import os
import sys

# The application lives where it sits on the CIRCUITPY drive. Appended, not
# prepended: circuitpy/code.py would shadow the standard library's code module.
sys.path.append(os.path.join(os.path.dirname(__file__), "..", "circuitpy"))
