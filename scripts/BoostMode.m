function [BBoost, TBoostRem, DelayTime, boostTimeAvailable] = BoostMode(BoostReq,TimeStep, boostTimeAvailable, DelayTime, maxBoostTime)


if boostTimeAvailable == 0

    RechargeDelay=1;
    DelayTime=4;


end

if BoostReq && boostTimeAvailable > DelayTime 
            
    % Reduce boost time available while boost is active
    boostTimeAvailable = max(0, boostTimeAvailable - TimeStep);
    BoostAct=1;        
else
    % Recharge boost time when not in use
    boostTimeAvailable = min(maxBoostTime, boostTimeAvailable + (TimeStep / 2));
    BoostAct=0;       
end

DelayTime = DelayTime-TimeStep;
TBoostRem=boostTimeAvailable;
BBoost=BoostAct;