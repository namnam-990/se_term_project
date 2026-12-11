const policyForm = document.getElementById("policy-form");
const policyMessage = document.getElementById("policy-message");
const policyFields = Array.from(policyForm.querySelectorAll("input[name]"));
const savePolicyButton = policyForm.querySelector("button[type=submit]");
const retryPolicyButton = document.getElementById("policy-retry");

function setPolicyFormDisabled(disabled) {
  for (const field of policyFields) field.disabled = disabled;
  savePolicyButton.disabled = disabled;
}

function fillPolicyForm(policy) {
  for (const field of policyFields) {
    if (field.type === "checkbox") field.checked = policy[field.name];
    else field.value = policy[field.name];
  }
}

async function loadPolicy() {
  setPolicyFormDisabled(true);
  retryPolicyButton.hidden = true;
  policyMessage.textContent = "운영 정책을 불러오는 중입니다.";
  try {
    fillPolicyForm(await api("/api/policies/current"));
    policyMessage.textContent = "";
    setPolicyFormDisabled(false);
  } catch (error) {
    policyMessage.textContent = error.message || "운영 정책을 불러오지 못했습니다.";
    retryPolicyButton.hidden = false;
  }
}

policyForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const body = Object.fromEntries(policyFields.map((field) => [
    field.name, field.type === "checkbox" ? field.checked : field.valueAsNumber,
  ]));
  setPolicyFormDisabled(true);
  try {
    const policy = await api("/api/admin/policies/current", { method: "PUT", body });
    fillPolicyForm(policy);
    const mode = policy.exam_mode ? "시험 기간" : "평상시";
    policyMessage.textContent = mode + " 정책을 저장했습니다. 새 예약부터 적용됩니다.";
  } catch (error) {
    policyMessage.textContent = error.message || "운영 정책을 저장하지 못했습니다.";
  } finally {
    setPolicyFormDisabled(false);
  }
});

retryPolicyButton.addEventListener("click", loadPolicy);
loadPolicy();
