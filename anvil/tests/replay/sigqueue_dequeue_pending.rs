#[repr(C)]
pub struct list_head {
    pub next: *mut list_head,
    pub prev: *mut list_head,
}

#[repr(C)]
pub struct sigset_t {
    pub sig: [u64; 1],
}

#[repr(C)]
pub struct sigpending {
    pub list: list_head,
    pub signal: sigset_t,
}

unsafe fn sigemptyset(set: *mut sigset_t) {
    core::ptr::write_volatile((*set).sig.as_mut_ptr(), 0);
}

unsafe fn list_empty(head: *const list_head) -> bool {
    core::ptr::read_volatile(&(*head).next) as *const list_head == head
}

unsafe fn __list_splice(list: *const list_head, prev: *mut list_head, next: *mut list_head) {
    let first = (*list).next;
    let last = (*list).prev;
    (*first).prev = prev;
    (*prev).next = first;
    (*last).next = next;
    (*next).prev = last;
}

unsafe fn init_list_head(list: *mut list_head) {
    core::ptr::write_volatile(&mut (*list).next, list);
    core::ptr::write_volatile(&mut (*list).prev, list);
}

unsafe fn list_splice_init(list: *mut list_head, head: *mut list_head) {
    if !list_empty(list) {
        __list_splice(list, head, (*head).next);
        init_list_head(list);
    }
}

#[no_mangle]
pub unsafe extern "C" fn sigqueue_dequeue_pending(queue: *mut sigpending, head: *mut list_head) {
    sigemptyset(&mut (*queue).signal);
    list_splice_init(&mut (*queue).list, head);
}
