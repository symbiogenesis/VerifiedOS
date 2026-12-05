(* SPDX-License-Identifier: Apache-2.0 *)
(* =========================================================================
   Fixed-cadence notification model for R-05-156c, R-05-156d and R-05-156e.
   The public schedule has two-cycle intervals, one reserved work slot and
   one private cell per interval. The input admits at most one submission
   per interval. One timing grant permits one occupied interval to be
   disclosed during the confidentiality lifetime.
   (*| BEGIN derived: cited entries |*)
   Owner: docs/requirements-register.md
   Requirements: R-05-156c R-05-156d R-05-156e
   SHA256: 07bbfeaeddb66e7fcb6a1f60462fdaf5d8f8c8c3e95969e71a9b8b50981797d5
   (*| END derived |*)
   ========================================================================= *)

From Stdlib Require Import Arith Bool List.
Require Import SecurityPolicyModel.
Import ListNotations.

Record IntervalRight := {
  timing_recipient : nat;
  timing_site : nat;
  first_cycle : nat;
  last_cycle : nat
}.

Definition witness_IntervalRight : IntervalRight :=
  {| timing_recipient := 0; timing_site := 1; first_cycle := 5; last_cycle := 9 |}.

(* The input carries the actual site's value and source timestamp. A vacant
   cell, or a submission outside the half-open interval, yields silence. *)
Definition bucket (site start : nat) (sample : option SystemInput) : option nat :=
  match sample with
  | None => None
  | Some i =>
      let arrived := i.(arrives) site in
      if (start <=? arrived) && (arrived <? start + 2)
      then Some (i.(delivers) site) else None
  end.

Definition permitted (right : option IntervalRight) (auth : SystemInput)
    (recipient site start : nat) : bool :=
  match right with
  | None => false
  | Some r =>
      let tick := start + 2 in
      (r.(timing_recipient) =? recipient) && (r.(timing_site) =? site) &&
      (r.(first_cycle) <=? start) && (tick <=? r.(last_cycle)) &&
      licensed (consent_powerbox auth tick) recipient site
  end.

(* The caller obtains current lifecycle and timing authority independently at
   each tick. Neither a renewed right nor a later grant replenishes spent. *)
Definition AuthorityAt := nat -> SystemInput * option IntervalRight.

Definition pulse (authorities : AuthorityAt) (recipient site start : nat)
    (spent : bool) (sample : option SystemInput) : option nat :=
  let '(auth, timing) := authorities (start + 2) in
  if negb spent && permitted timing auth recipient site start
  then bucket site start sample else None.

Definition occupied (result : option nat) : bool :=
  match result with Some _ => true | None => false end.

Fixpoint deliveries (authorities : AuthorityAt) (recipient site start : nat)
    (spent : bool) (samples : list (option SystemInput)) : list (option nat) :=
  match samples with
  | [] => []
  | sample :: rest =>
      let result := pulse authorities recipient site start spent sample in
      result :: deliveries authorities recipient site (start + 2)
                         (spent || occupied result) rest
  end.

Theorem spent_stays_silent : forall authorities recipient site samples start,
  deliveries authorities recipient site start true samples = repeat None (length samples).
Proof.
  intros authorities recipient site samples. induction samples as [|sample rest IH].
  - reflexivity.
  - intro start. cbn [deliveries length repeat]. unfold pulse.
    destruct (authorities (start + 2)). simpl. rewrite IH. reflexivity.
Qed.

(* Silence is a symbol at every public tick. With at most one release there
   are H + 1 timing transcripts in the candidate alphabet, including the run
   that is silent through the entire horizon. *)
Fixpoint timing_words (horizon : nat) : list (list bool) :=
  match horizon with
  | O => [[]]
  | S h => (true :: repeat false h) :: map (cons false) (timing_words h)
  end.

Lemma silent_word : forall h, In (repeat false h) (timing_words h).
Proof.
  induction h as [|h IH]; simpl; [tauto|].
  right. apply in_map. exact IH.
Qed.

Theorem timing_alphabet_size : forall h, length (timing_words h) = S h.
Proof.
  induction h as [|h IH]; simpl; [reflexivity|].
  rewrite length_map, IH. reflexivity.
Qed.

Theorem lifetime_timing_bound : forall authorities recipient site samples start spent,
  In (map occupied (deliveries authorities recipient site start spent samples))
     (timing_words (length samples)).
Proof.
  intros authorities recipient site samples. induction samples as [|sample rest IH].
  - intros. simpl. tauto.
  - intros start spent. cbn [deliveries length map timing_words].
    destruct (pulse authorities recipient site start spent sample) as [value|].
    + left. cbn [occupied]. rewrite orb_true_r, spent_stays_silent, map_repeat.
      reflexivity.
    + right. cbn [occupied]. apply in_map. apply IH.
Qed.

(* The observer may choose to probe before the tick based on its own prior
   replies and payloads. A separate reserved probe endpoint has a public
   available response, independent of the private notification cell. *)
Record TickView := {
  delivered_at : nat;
  probe_answer : option bool;
  payload : option nat
}.

Definition witness_TickView : TickView :=
  {| delivered_at := 7; probe_answer := None; payload := Some 42 |}.

Definition Strategy := list TickView -> bool.

Inductive ProbeRoute := ReservedCell | SharedCell.

(* The probe runs between the two enqueue cycles. On the shared route the
   probe has to compete for the actual cell holding an early submission. *)
Definition cell_free (route : ProbeRoute) (site start : nat)
    (sample : option SystemInput) : bool :=
  match route, sample with
  | SharedCell, Some i => negb (i.(arrives) site =? start)
  | _, _ => true
  end.

Fixpoint execute (route : ProbeRoute) (strategy : Strategy) (observer : nat)
    (authorities : AuthorityAt) (recipient site start : nat) (spent : bool)
    (past : list TickView) (samples : list (option SystemInput)) : list TickView :=
  match samples with
  | [] => []
  | sample :: rest =>
      let reply := if strategy past then Some (cell_free route site start sample) else None in
      let result := pulse authorities recipient site start spent sample in
      let tick := {| delivered_at := start + 2; probe_answer := reply;
                     payload := if observer =? recipient then result else None |} in
      tick :: execute route strategy observer authorities recipient site (start + 2)
                (spent || occupied result) (tick :: past) rest
  end.

(* The simulator consumes only the permitted result (or silence) per tick.
   The observer's strategy sees its history newest tick first in both runs. *)
Fixpoint observe (strategy : Strategy) (member : bool) (start : nat)
    (past : list TickView) (results : list (option nat)) : list TickView :=
  match results with
  | [] => []
  | result :: rest =>
      let tick := {| delivered_at := start + 2;
                     probe_answer := if strategy past then Some true else None;
                     payload := if member then result else None |} in
      tick :: observe strategy member (start + 2) (tick :: past) rest
  end.

Theorem reserved_cell_simulated : forall strategy observer authorities recipient site
    samples start spent past,
  execute ReservedCell strategy observer authorities recipient site start spent past samples =
  observe strategy (observer =? recipient) start past
    (deliveries authorities recipient site start spent samples).
Proof.
  intros strategy observer authorities recipient site samples.
  induction samples as [|sample rest IH].
  - reflexivity.
  - intros start spent past. cbn [execute deliveries observe cell_free].
    f_equal. apply IH.
Qed.

Lemma hidden_delivery_cannot_change_probe : forall strategy results start past,
  observe strategy false start past results =
  observe strategy false start past (repeat None (length results)).
Proof.
  intros strategy results. induction results as [|result rest IH].
  - reflexivity.
  - intros start past. simpl. f_equal. apply IH.
Qed.

Lemma ticks_include_silence : forall authorities recipient site samples start spent,
  length (deliveries authorities recipient site start spent samples) = length samples.
Proof.
  intros authorities recipient site samples. induction samples as [|sample rest IH].
  - reflexivity.
  - intros start spent. cbn [deliveries length]. f_equal. apply IH.
Qed.

Theorem other_observer_sees_only_public_ticks : forall strategy observer authorities
    recipient site samples start spent past, observer <> recipient ->
  execute ReservedCell strategy observer authorities recipient site start spent past samples =
  observe strategy false start past (repeat None (length samples)).
Proof.
  intros. rewrite reserved_cell_simulated. apply Nat.eqb_neq in H. rewrite H.
  rewrite hidden_delivery_cannot_change_probe, ticks_include_silence. reflexivity.
Qed.

(* Define equality of the permitted outcomes without running the observer
   or consulting a probe. At each tick the two histories agree on interval
   membership and payload, with no equality premise on the exact timestamp. *)
Fixpoint same_buckets (site start : nat) (xs ys : list (option SystemInput)) : Prop :=
  match xs, ys with
  | [], [] => True
  | x :: xr, y :: yr => bucket site start x = bucket site start y /\
                         same_buckets site (start + 2) xr yr
  | _, _ => False
  end.

Lemma same_buckets_deliver : forall authorities recipient site xs ys start spent,
  same_buckets site start xs ys ->
  deliveries authorities recipient site start spent xs =
  deliveries authorities recipient site start spent ys.
Proof.
  intros authorities recipient site xs. induction xs as [|x xr IH].
  - intros [|y yr] start spent H; [reflexivity|contradiction].
  - intros [|y yr] start spent H; [contradiction|].
    destruct H as [Hb Hr]. cbn [deliveries].
    assert (E : pulse authorities recipient site start spent x =
                pulse authorities recipient site start spent y).
    { unfold pulse. destruct (authorities (start + 2)) as [auth right].
      destruct (negb spent && permitted right auth recipient site start); [exact Hb|reflexivity]. }
    rewrite E. f_equal. apply IH. exact Hr.
Qed.

Theorem equal_buckets_hide_subinterval_arrivals :
  forall authorities recipient site xs ys start spent strategy observer past,
  same_buckets site start xs ys ->
  execute ReservedCell strategy observer authorities recipient site start spent past xs =
  execute ReservedCell strategy observer authorities recipient site start spent past ys.
Proof.
  intros. rewrite !reserved_cell_simulated, (same_buckets_deliver _ _ _ _ _ _ _ H).
  reflexivity.
Qed.

Definition source (arrival value : nat) : SystemInput :=
  {| consent_input with arrives := fun _ => arrival; delivers := fun _ => value |}.

Definition example_authorities : AuthorityAt :=
  fun _ => (consent_input, Some witness_IntervalRight).

Example boundary_and_lifetime_cases :
  deliveries example_authorities 0 1 5 false [Some (source 6 42); None] = [Some 42; None] /\
  deliveries example_authorities 0 1 5 false [None; Some (source 7 42)] = [None; Some 42] /\
  deliveries example_authorities 0 1 5 false [Some (source 5 42); Some (source 8 99)] =
    [Some 42; None] /\
  deliveries example_authorities 0 1 5 false [None; None] = [None; None].
Proof. repeat split; reflexivity. Qed.

Example losing_the_spent_bit_exceeds_the_lifetime_alphabet :
  let before := deliveries example_authorities 0 1 5 false [Some (source 6 42)] in
  let after_reset := deliveries example_authorities 0 1 7 false [Some (source 7 99)] in
  ~ In (map occupied (before ++ after_reset)) (timing_words 2).
Proof. cbn. intros [H|[H|[H|H]]]; discriminate || contradiction. Qed.

Example independent_timing_right_required :
  licensed (consent_powerbox consent_input 7) 0 1 = true /\
  pulse (fun _ => (consent_input, None)) 0 1 5 false (Some (source 6 42)) = None /\
  pulse example_authorities 1 1 5 false (Some (source 6 42)) = None /\
  pulse example_authorities 0 3 5 false (Some (source 6 42)) = None /\
  pulse example_authorities 0 1 9 false (Some (source 10 42)) = None /\
  pulse (fun _ => (quiet, Some witness_IntervalRight)) 0 1 5 false (Some (source 6 42)) = None.
Proof. repeat split; reflexivity. Qed.

Example a_shared_capacity_probe_breaks_the_bucket_equivalence :
  same_buckets 1 5 [Some (source 5 42)] [Some (source 6 42)] /\
  deliveries example_authorities 0 1 5 false [Some (source 5 42)] = [Some 42] /\
  deliveries example_authorities 0 1 5 false [Some (source 6 42)] = [Some 42] /\
  execute SharedCell (fun _ => true) 1 example_authorities 0 1 5 false [] [Some (source 5 42)] <>
  execute SharedCell (fun _ => true) 1 example_authorities 0 1 5 false [] [Some (source 6 42)].
Proof. repeat split; discriminate || reflexivity. Qed.
