import { z } from "zod";

// The Content Security Policy forbids eval. Zod otherwise probes for it to
// compile faster validators, which the browser reports as a blocked script.
z.config({ jitless: true });
