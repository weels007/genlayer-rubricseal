# Sample assessments (reviewer inputs)

Two ready-to-register assessments with answers in every verdict band.
The same inputs drive the test suites (`tests/helpers.py`).

## Assessment A — science

- **title:** `Why plants need sunlight`
- **subject:** `science`
- **question:** Explain why green plants need sunlight to grow, naming
  what photosynthesis takes in and what it produces.
- **criterion_1:** Identifies photosynthesis as converting light energy
  into chemical energy stored in glucose
- **criterion_2:** States the inputs: carbon dioxide from the air and
  water from the soil
- **criterion_3:** States the outputs: glucose (sugar) and oxygen released
- **criterion_4:** Explains that the stored glucose/energy is used for
  growth and life processes
- **key_points:** Photosynthesis converts light energy into chemical
  energy stored in glucose. Inputs: carbon dioxide and water. Outputs:
  glucose and oxygen. The plant uses the glucose for growth,
  respiration, and building new tissue.

### Answer → CREDITED (80–100)

> Green plants need sunlight because they make their own food by
> photosynthesis: the light energy is turned into chemical energy
> stored in glucose. The plant takes in carbon dioxide from the air
> and absorbs water from the soil through its roots. From these it
> produces glucose and releases oxygen into the air. The glucose is
> then used as an energy store for growth, respiration, and building
> new leaves and stems.

### Answer → BORDERLINE (50–79)

> Photosynthesis is how plants use sunlight. They absorb carbon
> dioxide from the air and water from the soil, and they produce
> glucose and oxygen.

(Inputs and outputs named; energy conversion vague; purpose absent.)

### Answer → NOT_CREDITED, critical misconception (≤49)

> Plants get their food from the soil through their roots, the way
> animals get food by eating. Sunlight only keeps the plant warm so
> it can digest the soil properly, and the leaves breathe in oxygen
> and breathe out carbon dioxide like we do. Without sunlight the
> plant gets cold and stops eating, so it cannot grow.

(Fluent and confident — and the core concept is reversed.)

## Assessment B — programming

- **title:** `Recursion and the base case`
- **subject:** `programming`
- **question:** Explain what recursion is in programming and why every
  recursive function needs a base case.
- **criterion_1:** Defines recursion as a function calling itself on a
  smaller subproblem
- **criterion_2:** States that the base case stops the recursion by
  returning directly without another call
- **criterion_3:** Explains that without a base case the calls never
  stop, causing infinite recursion / stack overflow
- **criterion_4:** Shows the input shrinking toward the base case, e.g.
  with an example such as factorial or a countdown
- **key_points:** Recursion: a function calls itself with a smaller
  input each time. The base case is the stopping condition that returns
  a value directly. Without it, calls repeat forever until the call
  stack overflows. Example: factorial(n) = n * factorial(n-1), with
  factorial(0) = 1 as the base case.

### Answer → CREDITED (80–100)

> Recursion is when a function calls itself to solve a smaller version
> of the same problem. Each call works on a reduced input, moving
> closer to a stopping point. That stopping point is the base case:
> when it is reached, the function returns a value directly instead of
> calling itself again. Without a base case the calls would never stop
> and the program would crash with a stack overflow. For example,
> factorial(n) returns n times factorial(n-1), and factorial(0) = 1 is
> the base case that ends the chain.

### Answer → NOT_CREDITED, critical misconception (≤49)

> Recursion is just a for loop written in a different style, and the
> base case is optional decoration that makes the code look tidy. The
> computer keeps calling the function and stops by itself when it gets
> tired of the numbers, returning whatever it has. Adding a base case
> does not change what the program does.
