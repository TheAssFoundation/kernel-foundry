extern "C" {
    fn is_x86_event(event: *mut u8) -> i32;
}

#[no_mangle]
pub unsafe extern "C" fn is_pebs_counter_event_group(event: *mut u8) -> bool {
    let leader = *(event.add(144) as *const *mut u8);
    is_x86_event(leader) != 0 && *(leader.add(460) as *const i32) & 0x80 != 0
}
