// Opt out of CopilotKit runtime telemetry unless explicitly re-enabled. Imported first by the
// runtime route so it runs before @copilotkit/runtime is evaluated.
process.env.COPILOTKIT_TELEMETRY_DISABLED ??= "true";

export {};
