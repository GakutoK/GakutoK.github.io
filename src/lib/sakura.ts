const smoothstep = (value: number) => {
    const progress = Math.min(1, Math.max(0, value));
    return progress * progress * (3 - 2 * progress);
};

/** Canvas ignores alpha outside 0..1, so an expired petal must remain fully transparent. */
export function petalOpacity(age: number, life: number): number {
    if (age <= 0 || age >= life) return 0;
    return smoothstep(age / .25) * smoothstep((life - age) / 1.4);
}
