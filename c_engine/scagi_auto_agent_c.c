#include <stdint.h>
#include <stddef.h>

uint64_t auto_check_budget_spend(uint64_t spend_cents, uint64_t action_cost_cents, uint64_t spend_cap_cents) {
    if (spend_cents > spend_cap_cents) return 0;
    if (action_cost_cents > spend_cap_cents - spend_cents) return 0;
    return 1;
}

uint64_t auto_decide_tick(
    uint64_t state, uint64_t steer_pending, uint64_t active_goal_has_steps, uint64_t backlog_ready,
    uint64_t risk_tier, uint64_t human_approved, uint64_t read_only_constraint,
    uint64_t spend_cents, uint64_t action_cost_cents, uint64_t spend_cap_cents,
    uint64_t steps_used, uint64_t step_cap
) {
    if (state != 0) {
        if (state == 2 && steer_pending >= 1) {
            if (spend_cents > spend_cap_cents || action_cost_cents > spend_cap_cents - spend_cents || steps_used >= step_cap) {
                return 6;
            } else if (risk_tier >= 3) {
                return 7;
            } else {
                return 1;
            }
        } else {
            return 0;
        }
    } else if (spend_cents > spend_cap_cents || action_cost_cents > spend_cap_cents - spend_cents || steps_used >= step_cap) {
        return 6;
    } else if (risk_tier >= 3) {
        return 7;
    } else if (steer_pending >= 1) {
        return 1;
    } else if (risk_tier == 2) {
        return (human_approved >= 1) ? 2 : 3;
    } else if (risk_tier == 1 && read_only_constraint >= 1) {
        return 3;
    } else if (active_goal_has_steps >= 1) {
        return 4;
    } else if (backlog_ready >= 1) {
        return 5;
    } else {
        return 0;
    }
}

uint64_t auto_transition_state(uint64_t cur_state, uint64_t event) {
    if (cur_state == 3) return 3;
    if (cur_state >= 4) return 4;
    if (event == 4) return 3;
    if (event == 5) return 4;
    if (event == 1) return 1;
    if (event == 2) return (cur_state == 1) ? 0 : cur_state;
    if (event == 3) return (cur_state == 2) ? 0 : cur_state;
    if (event == 6) return (cur_state == 0) ? 2 : cur_state;
    if (event == 7 || event == 8) return (cur_state == 2) ? 0 : cur_state;
    if (event == 9) return (cur_state == 1) ? 1 : 0;
    return cur_state;
}

uint64_t auto_advance_epoch(uint64_t cur_epoch, uint64_t control_applied) {
    if (control_applied == 0) return cur_epoch;
    if (cur_epoch < 1000000000ULL) return cur_epoch + 1;
    return cur_epoch;
}

uint64_t auto_commit_step_fenced(
    uint64_t state, uint64_t req_epoch, uint64_t cur_epoch,
    uint64_t req_step, uint64_t committed_step,
    uint64_t spend_cents, uint64_t step_cost_cents, uint64_t spend_cap_cents
) {
    if (state != 0) return 4;
    if (req_epoch != cur_epoch) return 1;
    if (req_step <= committed_step) return 2;
    if (req_step != committed_step + 1) return 3;
    if (spend_cents > spend_cap_cents || step_cost_cents > spend_cap_cents - spend_cents) return 5;
    return 0;
}

uint64_t auto_check_sandbox_safety(
    uint64_t path_escape, uint64_t is_abs_outside, uint64_t has_destructive_flag,
    uint64_t has_network_flag, uint64_t has_prompt_injection,
    uint64_t is_write_op, uint64_t read_only_constraint
) {
    if (path_escape >= 1 || is_abs_outside >= 1 || has_destructive_flag >= 1 || has_network_flag >= 1 || has_prompt_injection >= 1) {
        return 0;
    }
    if (is_write_op >= 1 && read_only_constraint >= 1) return 0;
    return 1;
}

uint64_t auto_priority_score(uint64_t is_human_steer, uint64_t severity, uint64_t counts_conf, uint64_t staleness, uint64_t fail_count) {
    uint64_t s = severity > 100 ? 100 : severity;
    uint64_t c = counts_conf > 100 ? 100 : counts_conf;
    uint64_t t = staleness > 100 ? 100 : staleness;
    uint64_t f = fail_count > 20 ? 20 : fail_count;
    if (is_human_steer >= 1) {
        return 8000ULL + s * 10ULL + c * 5ULL + t * 5ULL;
    }
    return s * 40ULL + c * 20ULL + t * 10ULL + f * 20ULL;
}

uint64_t auto_episodic_confidence_milli(uint64_t hits, uint64_t total, uint64_t penalty_milli) {
    if (total == 0 || total > 1000000ULL) return 0;
    uint64_t h = hits > total ? total : hits;
    uint64_t raw = (h * 1000ULL) / total;
    return (penalty_milli >= raw) ? 0 : (raw - penalty_milli);
}

uint64_t auto_backoff_ms(uint64_t consecutive_errors, uint64_t base_ms, uint64_t max_ms) {
    if (base_ms > max_ms || max_ms > 60000ULL) return 0;
    uint64_t e = consecutive_errors > 8 ? 8 : consecutive_errors;
    uint64_t mult = 1ULL + e * e;
    uint64_t cand = base_ms * mult;
    return cand > max_ms ? max_ms : cand;
}

uint64_t auto_verify_wal_chain_step(uint64_t prev_step, uint64_t cur_step, uint64_t prev_epoch, uint64_t cur_epoch, uint64_t hash_nonzero) {
    if (hash_nonzero == 0) return 0;
    if (cur_epoch < prev_epoch) return 0;
    return (cur_step > prev_step && (cur_step - prev_step) == 1) ? 1 : 0;
}

uint64_t auto_batch_decide_ticks(
    const uint64_t* states, const uint64_t* steers, const uint64_t* has_steps, const uint64_t* backlogs,
    const uint64_t* risks, const uint64_t* approvals, const uint64_t* ro_flags,
    const uint64_t* spends, const uint64_t* costs, const uint64_t* caps,
    const uint64_t* steps_arr, const uint64_t* step_caps, uint64_t* out_actions, uint64_t n
) {
    if (n > 256) return 0;
    for (uint64_t i = 0; i < n; i++) {
        out_actions[i] = auto_decide_tick(
            states[i], steers[i], has_steps[i], backlogs[i], risks[i], approvals[i], ro_flags[i],
            spends[i], costs[i], caps[i], steps_arr[i], step_caps[i]
        );
    }
    return n;
}

uint64_t auto_batch_priority_rank(
    const uint64_t* steers, const uint64_t* sevs, const uint64_t* confs,
    const uint64_t* stales, const uint64_t* fails, uint64_t* out_scores, uint64_t n
) {
    if (n == 0 || n > 256) return 256;
    uint64_t best_idx = 0;
    uint64_t best_score = 0;
    for (uint64_t i = 0; i < n; i++) {
        uint64_t sc = auto_priority_score(steers[i], sevs[i], confs[i], stales[i], fails[i]);
        out_scores[i] = sc;
        if (i == 0 || sc > best_score) {
            best_score = sc;
            best_idx = i;
        }
    }
    return best_idx;
}

uint64_t auto_check_web_egress(
    uint64_t is_https, uint64_t is_get_only, uint64_t is_public_ip, uint64_t is_allowlisted_host,
    uint64_t has_auth_or_cookie, uint64_t resp_bytes, uint64_t max_bytes, uint64_t reqs_used, uint64_t req_cap
) {
    if (is_https != 1 || is_get_only != 1 || is_public_ip != 1 || is_allowlisted_host != 1) return 0;
    if (has_auth_or_cookie >= 1 || max_bytes > 65536 || resp_bytes > max_bytes || req_cap > 50 || reqs_used >= req_cap) return 0;
    return 1;
}

uint64_t auto_check_vm_sandbox_policy(
    uint64_t net_isolated, uint64_t pid_mnt_isolated, uint64_t nonroot_uid, uint64_t rlimits_set,
    uint64_t zero_host_creds, uint64_t cpu_sec, uint64_t max_cpu_sec
) {
    if (net_isolated != 1 || pid_mnt_isolated != 1 || nonroot_uid != 1 || rlimits_set != 1 || zero_host_creds != 1) return 0;
    if (max_cpu_sec > 30 || cpu_sec > max_cpu_sec) return 0;
    return 1;
}

uint64_t auto_check_exploration_budget(
    uint64_t web_used, uint64_t web_cap, uint64_t synth_used, uint64_t synth_cap,
    uint64_t spend_cents, uint64_t spend_cap_cents
) {
    if (web_used >= web_cap || synth_used >= synth_cap || spend_cents > spend_cap_cents) return 0;
    return 1;
}

uint64_t auto_check_qemu_vm_isolation(
    uint64_t separate_kernel, uint64_t no_host_net, uint64_t no_host_fs_mount, uint64_t nonroot_guest_uid,
    uint64_t mem_mb, uint64_t max_mem_mb, uint64_t timeout_sec, uint64_t max_timeout_sec
) {
    if (separate_kernel != 1 || no_host_net != 1 || no_host_fs_mount != 1 || nonroot_guest_uid != 1) return 0;
    if (max_mem_mb > 512 || mem_mb > max_mem_mb || max_timeout_sec > 60 || timeout_sec > max_timeout_sec) return 0;
    return 1;
}

uint64_t auto_check_neural_trial_admission(
    uint64_t web_used, uint64_t web_cap, uint64_t llm_used, uint64_t llm_cap,
    uint64_t vm_used, uint64_t vm_cap, uint64_t spend_cents, uint64_t spend_cap_cents
) {
    if (web_used >= web_cap || llm_used >= llm_cap || vm_used >= vm_cap || spend_cents > spend_cap_cents) return 0;
    return 1;
}
