const PRIME32_1: u32 = 2654435761;
const PRIME32_2: u32 = 2246822519;

#[no_mangle]
pub unsafe extern "C" fn xxh32_round(seed: u32, input: u32) -> u32 {
    let mut seed = seed;
    seed = seed.wrapping_add(input.wrapping_mul(PRIME32_2));
    seed = (seed << 13) | (seed >> (32 - 13));
    seed = seed.wrapping_mul(PRIME32_1);
    seed
}
